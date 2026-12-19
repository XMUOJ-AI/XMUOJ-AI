import re
from urllib.parse import unquote_to_bytes

from rest_framework import serializers
from rest_framework.parsers import JSONParser
from rest_framework.throttling import UserRateThrottle
from knowledge.models import KnowledgePoint
from rag.services import search
from agent_service.policy import available
from utils.contract_api import ContractAPIView, ContractSerializer, idempotency_key
from . import services
from .review import recent_review


class RefreshInput(ContractSerializer):
    target_knowledge_code = serializers.RegexField(r"^[a-z][a-z0-9_]{0,63}$", allow_null=True, required=False)


class ClassQuery(ContractSerializer):
    class_id = serializers.UUIDField()


class WeaknessQuery(ContractSerializer):
    limit = serializers.IntegerField(min_value=1, max_value=10, default=5)


def validate(serializer_class, data):
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def query_data(request):
    if any(len(values) != 1 for _, values in request.query_params.lists()):
        services.fail("INPUT_INVALID", "查询参数不能重复")
    return request.query_params.dict()


def audit_reason(request):
    """Decode the HTTP wire representation once; services receive Unicode text."""
    value = request.headers.get("X-Audit-Reason", "")
    if (len(value) > 4096 or re.search(r"[^\x20-\x7e]|%(?![0-9A-Fa-f]{2})", value)):
        services.fail("INPUT_INVALID", "审计理由须为 UTF-8 百分号编码，编码后最长 4096 字节")
    try:
        reason = unquote_to_bytes(value).decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        services.fail("INPUT_INVALID", "审计理由不是有效的 UTF-8")
    if len(reason) > 1000 or re.search(r"[\x00-\x1f\x7f-\x9f]", reason):
        services.fail("INPUT_INVALID", "审计理由最长 1000 个字符且不能含控制字符")
    return reason.strip()


class ProfileAPI(ContractAPIView):
    def get(self, request):
        if request.query_params:
            services.fail("INPUT_INVALID", "不支持额外查询参数")
        return self.success(services.student_profile(request.user.pk))


class ReviewAPI(ContractAPIView):
    def get(self, request):
        if request.query_params:
            services.fail("INPUT_INVALID", "复盘只支持当前登录用户，不接受查询参数")
        review = recent_review(request.user.pk)
        review["model_available"] = available()
        return self.success(review)


class WeaknessAPI(ContractAPIView):
    def get(self, request):
        data = validate(WeaknessQuery, query_data(request))
        return self.success(services.weakness(request.user.pk, **data))


class PathAPI(ContractAPIView):
    def get(self, request):
        if request.query_params:
            services.fail("INPUT_INVALID", "不支持额外查询参数")
        return self.success(services.current_path(request.user.pk))


class RefreshAPI(ContractAPIView):
    def post(self, request):
        data = validate(RefreshInput, request.data)
        key = idempotency_key(request, "LEARNING_INPUT_INVALID") if "Idempotency-Key" in request.headers else None
        response = self.success(services.refresh_path(request.user.pk, data.get("target_knowledge_code"), key))
        return response

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if response.status_code == 429:
            from django.conf import settings
            response["Retry-After"] = str(getattr(settings, "LEARNING_REFRESH_INTERVAL", 10))
        return response


class TeacherProfileAPI(ContractAPIView):
    def get(self, request, student_id):
        data = validate(ClassQuery, query_data(request))
        services.authorize_class(request.user, data["class_id"], student_id,
                                 audit_reason(request), self.request_id)
        return self.success(services.student_profile(student_id))


class ClassStatsAPI(ContractAPIView):
    def get(self, request):
        data = validate(ClassQuery, query_data(request))
        return self.success(services.class_stats(request.user, data["class_id"],
                            audit_reason(request), self.request_id))


class ReadingsThrottle(UserRateThrottle):
    scope = "readings"
    rate = "60/min"


class ReadingsAPI(ContractAPIView):
    """Same-origin, session-only. A query is not persisted, logged in URLs or sent to a generator."""
    parser_classes = (JSONParser,)
    throttle_classes = (ReadingsThrottle,)

    def post(self, request):
        data = request.data
        if (request.query_params or not isinstance(data, dict) or set(data) != {"knowledge_code", "query"}
                or not isinstance(data["knowledge_code"], str) or not re.fullmatch("[a-z][a-z0-9_]{0,63}", data["knowledge_code"])
                or not isinstance(data["query"], str) or not data["query"].strip() or len(data["query"]) > 500):
            services.fail("INPUT_INVALID", "请提供知识点和不超过 500 字的检索内容")
        point = KnowledgePoint.objects.filter(code=data["knowledge_code"], status="active").first()
        if not point:
            services.fail("NOT_FOUND", "知识点不存在或已停用", 404)
        result = search(data["query"], point.pk, timeout=2)
        methods = {"pgvector-bge512-v1": "semantic", "postgres-fts-lexical-v1": "keyword", "postgres-topic-fallback-v1": "topic"}
        return self.success({"method": methods.get(result["retrieval_version"], "semantic"),
                             "articles": [{key: item[key] for key in ("chunk_id", "title", "excerpt")} for item in result["hits"]]})
