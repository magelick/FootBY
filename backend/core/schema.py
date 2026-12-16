"""One explicit contract registry for all public REST operations."""

from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
    extend_schema_view,
    inline_serializer,
)
from rest_framework import serializers

from accounts import profile as ap
from accounts import views as a
from accounts.serializers import (
    EmailSerializer,
    ErrorSerializer,
    LoginSerializer,
    MessageSerializer,
    RegisterSerializer,
    ResetConfirmSerializer,
    RoleSerializer,
    TokenSerializer,
    UserSerializer,
)
from assessments import api as m
from parent_access import api as g
from parent_access import frontend as gf
from players import api as p
from players import frontend as pf
from privacy import frontend as vf
from privacy import notifications as vn
from privacy import serializers as vs
from privacy import views as v
from teams import frontend as tf
from teams import serializers as ts
from teams import views as t
from teams.lifecycle import LifecycleDetail, LifecycleOutput, TransferDetail


def register(
    view,
    method,
    response,
    request=None,
    *,
    status=200,
    success_statuses=(),
    many=False,
    permission="Подтверждённая активная сессия; объект доступен только в пределах текущих прав.",
    parameters=(),
):
    errors = {
        code: OpenApiResponse(ErrorSerializer, description=text)
        for code, text in (
            (400, "Неверные поля или состояние запроса"),
            (403, "Нет активной сессии, полномочий или CSRF"),
            (404, "Объект не существует или скрыт текущими правами"),
            (405, "Метод не поддерживается"),
            (409, "Конфликт состояния или повтор действия"),
            (429, "Ограничение частоты; Retry-After"),
            (500, "Внутренняя ошибка без приватных данных"),
        )
    }
    if many:
        response = response(many=True)
    decorator = extend_schema(
        request=request,
        responses=(
            {(200, "image/png"): OpenApiTypes.BINARY, (200, "image/jpeg"): OpenApiTypes.BINARY, **errors}
            if view is p.MediaView
            else {(200, "image/png"): OpenApiTypes.BINARY, **errors}
            if view is ap.PhotoView and method == "get"
            else {**{code: response for code in (status, *success_statuses)}, **errors}
        ),
        description=permission
        + (
            " Изменение требует X-CSRFToken из auth/csrf; Cookie sessionid. Переданные owner/role не дают прав."
            if method not in ("get", "list", "retrieve")
            else " Ответы не кешируются."
        ),
        parameters=[OpenApiParameter("id", OpenApiTypes.UUID, OpenApiParameter.PATH)] + list(parameters)
        if issubclass(view, g.PrivateViewSet) and method not in ("create", "list", "accept")
        else list(parameters),
        extensions={"x-permissions": permission},
    )
    extend_schema_view(**{method: decorator})(view)


def install():
    public = "Доступ без сессии. Изменения требуют CSRF; ограничения частоты действуют независимо от входа."
    coach = "Активный тренер этой команды и действующее основание обработки; чужой контекст скрыт."
    primary = "Только главный тренер активной команды; второй тренер не управляет доступом."
    parent = "Только адресат/родитель с актуальным подтверждением представителя, scope и основанием обработки."
    operator = "Только оператор с Django permission privacy.change_datasubjectrequest."
    register(a.CsrfView, "get", inline_serializer("Csrf", {"csrfToken": serializers.CharField()}), permission=public)
    for view, req, res, code in (
        (a.RegisterView, RegisterSerializer, UserSerializer, 201),
        (a.VerifyEmailView, TokenSerializer, UserSerializer, 200),
        (a.LoginView, LoginSerializer, UserSerializer, 200),
        (a.PasswordResetView, EmailSerializer, MessageSerializer, 202),
        (a.PasswordResetConfirmView, ResetConfirmSerializer, None, 204),
    ):
        register(view, "post", res, req, status=code, permission=public)
    register(a.LogoutView, "post", None, status=204)
    register(a.MeView, "get", UserSerializer)
    register(
        a.UserDetailView, "get", UserSerializer, permission="Только собственный профиль; чужой UUID возвращает 404."
    )
    register(a.RolesView, "post", UserSerializer, RoleSerializer, status=201)
    register(
        a.RoleContextView,
        "post",
        RoleSerializer,
        RoleSerializer,
        permission="Только роль, уже назначенная аккаунту; контекст не расширяет права.",
    )
    register(a.EmailChangeView, "post", MessageSerializer, EmailSerializer, status=202)
    register(a.EmailChangeConfirmView, "post", UserSerializer, TokenSerializer)
    register(t.TeamsView, "get", ts.TeamSerializer, many=True, permission=coach)
    register(
        t.TeamsView,
        "post",
        ts.TeamSerializer,
        ts.TeamSerializer,
        status=201,
        permission="Подтверждённый аккаунт с ролью coach; главный тренер назначается сервером.",
    )
    for method in ("get", "patch"):
        register(
            t.TeamView, method, ts.TeamSerializer, ts.TeamSerializer if method == "patch" else None, permission=coach
        )
    for view, serializer, permission in (
        (t.MembershipsView, ts.CoachMembershipSerializer, coach),
        (t.PlayersView, ts.PlayerMembershipSerializer, coach),
        (t.TeamHistoryView, ts.TeamEventSerializer, coach),
        (t.InvitationsView, LifecycleOutput, primary),
        (t.TransfersView, LifecycleOutput, primary),
        (
            t.IncomingInvitationsView,
            LifecycleOutput,
            "Только приглашения на подтверждённый email текущего аккаунта.",
        ),
        (t.IncomingTransfersView, LifecycleOutput, "Только передачи текущему адресату."),
    ):
        register(view, "get", serializer, many=True, permission=permission)
    register(
        t.InvitationsView,
        "post",
        ts.InvitationResultSerializer,
        ts.InvitationSerializer,
        status=201,
        permission=primary,
    )
    register(
        t.TransfersView, "post", ts.TransferResultSerializer, ts.TransferSerializer, status=201, permission=primary
    )
    action = OpenApiParameter("action", str, OpenApiParameter.PATH, enum=["accept", "reject", "cancel"])
    for view, out in (
        (t.InvitationActionView, ts.InvitationResultSerializer),
        (t.TransferActionView, ts.TransferResultSerializer),
    ):
        register(
            view,
            "post",
            out,
            permission="accept/reject — только адресат; cancel — только главный тренер. Проверяется состояние и срок.",
            parameters=[action],
        )
    for view in (t.LeaveTeamView, t.LeavePlayerView, t.ArchiveTeamView):
        register(
            view,
            "post",
            None,
            ts.ReasonSerializer,
            status=204,
            permission=primary
            if view != t.LeaveTeamView
            else "Участник команды; главный тренер должен сначала передать управление.",
        )
    register(
        p.PlayersView,
        "post",
        p.PlayerSerializer,
        p.CreatePlayerSerializer,
        status=201,
        permission=coach + " Для создания обязательно свободное одобренное основание basis_id.",
    )
    register(
        p.PlayerView, "get", p.PlayerSerializer, permission=coach + " Либо родитель с действующим разрешением profile."
    )
    register(p.PlayerView, "patch", p.PlayerSerializer, p.PlayerSerializer, permission=coach)
    register(
        p.DraftsView,
        "post",
        p.DraftSerializer,
        p.DraftSerializer,
        status=201,
        permission=coach + " Черновик сохраняет только неидентифицирующий allowlist; остальные поля отбрасываются.",
    )
    register(
        p.PhotoUploadView,
        "post",
        inline_serializer("AssetId", {"id": serializers.UUIDField()}),
        p.PhotoSerializer,
        status=201,
        permission=coach + " Дополнительно цель photo; multipart PNG/JPEG до 5 MiB.",
    )
    register(
        p.MediaView,
        "get",
        OpenApiTypes.BINARY,
        permission=coach
        + " Либо родитель с актуальным scope media и profile; цель photo. Приватный PNG/JPEG без публичного URL.",
    )
    team = OpenApiParameter("team_id", OpenApiTypes.UUID, required=True)
    filters = [
        team,
        OpenApiParameter("from", OpenApiTypes.DATE),
        OpenApiParameter("to", OpenApiTypes.DATE),
        OpenApiParameter("version", OpenApiTypes.UUID),
    ]
    assessment = (
        coach + " Родитель читает только published при scope assessments. Для записи требуется членство тренера."
    )
    register(
        m.Methodologies,
        "get",
        m.VersionOutput,
        many=True,
        permission="Активная сессия; только утверждённые версии методики.",
    )
    register(m.AssessmentList, "get", m.AssessmentOutput, many=True, permission=assessment, parameters=filters)
    register(m.AssessmentList, "post", m.AssessmentOutput, m.CreateInput, status=201, permission=coach)
    register(
        m.Progress,
        "get",
        m.AssessmentOutput,
        many=True,
        permission=assessment + " Только текущие опубликованные результаты, раздельно по версии.",
        parameters=filters,
    )
    register(m.AssessmentDetail, "get", m.AssessmentOutput, permission=assessment)
    register(m.AssessmentDetail, "patch", m.AssessmentOutput, m.EditInput, permission=coach + " Только draft.")
    register(m.Publish, "post", m.AssessmentOutput, permission=coach + " Только draft, публикация неизменяема.")
    register(
        m.Correct,
        "post",
        m.AssessmentOutput,
        m.CorrectionInput,
        status=201,
        permission=coach + " Новая версия с причиной исправления.",
    )
    for view, out in (
        (g.Requests, g.RequestOutput),
        (g.Children, g.GrantOutput),
        (g.Coaches, g.CoachOutput),
        (g.Notifications, g.NotificationOutput),
        (g.PlayerGrants, g.GrantOutput),
    ):
        register(
            view,
            "list",
            out,
            many=True,
            permission=(
                primary
                if view == g.PlayerGrants
                else "Только родитель-заявитель или адресат-тренер."
                if view == g.Requests
                else "Подтверждённый аккаунт parent; только разрешённый справочник взрослых."
                if view == g.Coaches
                else parent
            ),
            parameters=[team]
            if view == g.PlayerGrants
            else ([OpenApiParameter("q", str)] if view == g.Coaches else []),
        )
    for view, out in ((g.Requests, g.RequestOutput), (g.Children, g.GrantOutput)):
        register(
            view,
            "retrieve",
            out,
            permission=parent if view == g.Children else "Только родитель-заявитель или адресат-тренер.",
        )
    register(
        g.Requests,
        "create",
        g.RequestOutput,
        g.RequestInput,
        status=201,
        permission="Подтверждённый родитель; адресат из разрешённого справочника взрослых.",
    )
    for name, inp in (("approve", g.EvidenceInput), ("reject", g.RejectInput), ("cancel", g.EmptyInput)):
        register(
            g.Requests,
            name,
            g.RequestOutput,
            inp,
            permission="cancel — заявитель; approve/reject — адресат-тренер; approve требует полномочий главного и подтверждения оператора.",
        )
    register(
        g.Grants,
        "revoke",
        g.GrantOutput,
        g.ReasonInput,
        permission=primary + " Либо сам родитель, которому предоставлена связь.",
    )
    register(g.Invitations, "create", g.InvitationOutput, g.EvidenceInput, status=201, permission=primary)
    register(
        g.Invitations,
        "accept",
        gf.GrantReadOutput,
        g.TokenInput,
        permission=parent + " Одноразовый токен передаётся в body, не URL.",
    )
    for view, out, perm in (
        (v.ConsentList, vs.ConsentSerializer, "Свои согласия либо оператор."),
        (v.BasisList, vs.BasisSerializer, operator),
        (v.SubjectRequests, vs.SubjectRequestSerializer, "Свои обращения при актуальных полномочиях либо оператор."),
        (v.Deletions, vs.DeletionSerializer, operator),
        (v.AuditList, vs.AuditSerializer, "Только Django permission privacy.view_auditlog."),
        (v.NotificationList, vs.NotificationSerializer, "Только получатель и актуальное право чтения ресурса."),
    ):
        register(view, "get", out, many=True, permission=perm)
    for view, out, perm in (
        (v.ConsentList, vs.ConsentSerializer, operator),
        (v.BasisList, vs.BasisSerializer, operator),
        (v.SubjectRequests, vs.SubjectRequestSerializer, "Субъект или проверенный представитель."),
    ):
        register(view, "post", out, out, status=201, permission=perm)
    register(
        v.SubjectRequestDetail,
        "get",
        vs.SubjectRequestSerializer,
        permission="Заявитель с текущими полномочиями либо оператор.",
    )
    for view, out, inp, perm in (
        (v.ConsentRevoke, vs.ConsentSerializer, None, "Сам представитель либо оператор."),
        (v.BasisRevoke, vs.BasisSerializer, None, operator),
        (v.ResolveRequest, vs.SubjectRequestSerializer, vs.ResultSerializer, operator),
        (v.FinalizeDeletion, vs.DeletionSerializer, vs.ResultSerializer, operator),
        (v.ReconcileDeletion, vs.DeletionSerializer, None, operator),
        (v.NotificationRead, vs.NotificationSerializer, None, "Только получатель с текущим доступом к ресурсу."),
    ):
        register(view, "post", out, inp, permission=perm)
    impact = inline_serializer(
        "DeletionImpact", {"impact": serializers.DictField(), "consequences": serializers.CharField()}
    )
    register(v.DeleteAccount, "get", impact, permission="Только собственный аккаунт; последствия до подтверждения.")
    register(
        v.DeleteAccount,
        "post",
        vs.DeletionSerializer,
        vs.DeleteConfirmationSerializer,
        status=202,
        permission="Только собственный аккаунт; подтверждение обязательно; сессии прекращаются.",
    )

    # Frontend prerequisites extend the same documented, fail-closed registry.
    register(a.ResendVerificationView, "post", MessageSerializer, EmailSerializer, permission=public)
    register(
        a.RoleContextView,
        "get",
        inline_serializer("CurrentRoleContext", {"role": serializers.CharField(allow_null=True)}),
    )
    register(a.RoleContextView, "post", RoleSerializer, RoleSerializer)
    register(
        ap.ProfileView, "get", ap.ProfileOutput, parameters=[OpenApiParameter("role", str, enum=["coach", "parent"])]
    )
    register(
        ap.ProfileView,
        "patch",
        ap.ProfileOutput,
        ap.ProfileInput,
        parameters=[OpenApiParameter("role", str, enum=["coach", "parent"])],
    )
    register(ap.PhotoView, "get", OpenApiTypes.BINARY)
    register(
        ap.PhotoView,
        "post",
        inline_serializer("OwnProfilePhotoOutput", {"has_photo": serializers.BooleanField()}),
        inline_serializer("OwnProfilePhotoInput", {"photo": serializers.ImageField()}),
    )
    register(ap.PhotoView, "delete", None, status=204)
    register(tf.Dashboard, "get", tf.DashboardOutput, permission=coach)
    register(pf.PlayerCard, "get", pf.CardOutput, permission=coach)
    register(pf.PlayerCard, "patch", pf.CardOutput, p.PlayerSerializer, permission=coach)
    register(pf.AvailableBases, "get", pf.BasisOutput, many=True, permission=coach)
    register(pf.DraftDetail, "get", p.DraftSerializer, permission=coach)
    register(
        p.DraftsView,
        "get",
        p.DraftSerializer,
        many=True,
        permission=coach,
        parameters=[OpenApiParameter("team_id", OpenApiTypes.UUID, required=True)],
    )
    register(
        pf.ScopedPhotoUpload,
        "post",
        inline_serializer("AssetId", {"id": serializers.UUIDField()}),
        p.PhotoSerializer,
        status=201,
        permission=coach + " Цель photo проверяется в выбранной команде; приватное нормализованное PNG без метаданных.",
    )
    register(tf.RemoveAssistant, "post", None, ts.ReasonSerializer, status=204, permission=primary)
    for view in (LifecycleDetail, TransferDetail):
        register(
            view,
            "get",
            LifecycleOutput,
            permission="Только адресат или действующий отправитель/главный тренер; приглашение не выдаёт доступа к составу.",
        )

    register(
        gf.EvidenceChoices,
        "get",
        gf.EvidenceOutput,
        many=True,
        permission=primary,
        parameters=[
            OpenApiParameter("request_id", OpenApiTypes.UUID),
            OpenApiParameter("team_id", OpenApiTypes.UUID),
            OpenApiParameter("player_id", OpenApiTypes.UUID),
        ],
    )
    register(gf.OwnGrants, "get", gf.GrantReadOutput, many=True, permission=parent)
    register(gf.ParentCard, "get", gf.ParentCardOutput, permission=parent, parameters=[team])
    register(gf.ParentMedia, "get", OpenApiTypes.BINARY, permission=parent)
    register(
        g.Invitations, "list", gf.InvitationReadOutput, many=True, permission=parent + " Либо текущий главный тренер."
    )
    register(g.Invitations, "retrieve", gf.InvitationReadOutput, permission=parent + " Либо текущий главный тренер.")
    register(g.Invitations, "cancel", gf.InvitationReadOutput, g.EmptyInput, permission=primary)
    for view in (g.Children, g.PlayerGrants):
        register(
            view,
            "list",
            gf.GrantReadOutput,
            many=True,
            permission=parent if view == g.Children else primary,
            parameters=[team] if view == g.PlayerGrants else [],
        )
    register(g.Children, "retrieve", gf.GrantReadOutput, permission=parent)

    notification_role = OpenApiParameter("role", str, enum=["coach", "parent"])
    register(
        vn.Unread,
        "get",
        vn.CounterOutput,
        parameters=[notification_role],
        permission="Полный счётчик только текущих разрешённых уведомлений выбранной назначенной роли, до пагинации.",
    )
    register(
        vn.ReadAll,
        "post",
        vn.ReadAllOutput,
        g.EmptyInput,
        parameters=[notification_role],
        permission="Атомарная отметка всех текущих разрешённых уведомлений получателя, включая все страницы.",
    )
    register(
        vn.OpenNotification,
        "get",
        vn.TargetOutput,
        parameters=[notification_role],
        permission="Только получатель и текущие права выбранной роли; фиксированный относительный маршрут, старый недоступный объект404 без данных ребёнка.",
    )
    register(
        v.NotificationList,
        "get",
        vs.NotificationSerializer,
        many=True,
        parameters=[notification_role],
        permission="Только получатель; при role строгий текущий контекст, legacy безrole сохраняет существующий resolver.",
    )
    register(
        v.NotificationRead,
        "post",
        vs.NotificationSerializer,
        g.EmptyInput,
        parameters=[notification_role],
        permission="Получатель и текущее право роли; повторное прочтение идемпотентно.",
    )

    register(
        vf.LegacyConsentRevoke,
        "post",
        vf.LegacyReceiptOutput,
        g.EvidenceInput,
        permission="Только собственное прежнее согласие, привязанное к проверенному представителю/команде/ребёнку; общие неоднозначные записи требуют оператора. Отзыв только связанных legacy bases, без фиктивной privacy history.",
    )
    register(
        vf.PrivacySubjects,
        "get",
        vf.PrivacySubjectOutput,
        many=True,
        permission=parent
        + " Полномочия представителя независимы от отказа от просмотра; без profile grant имя скрыто.",
    )
    register(vf.PrivacyContext, "get", vf.PrivacyContextOutput, permission=parent)
    register(
        vf.DocumentRead,
        "get",
        vf.DocumentOutput,
        permission="Собственный исторический receipt либо текущие полномочия для действующего документа.",
        parameters=[OpenApiParameter("evidence_id", OpenApiTypes.UUID)],
    )
    register(
        vf.RepresentativeConsent,
        "post",
        vf.ConsentReceipt,
        vf.AcceptanceInput,
        status=201,
        success_statuses=(200,),
        permission=parent
        + " Сервер выводит scope/identity/review из записи оператора и документа; receipt не создаёт основание обработки или grant.",
    )
    register(
        vf.OwnSubjectRequests,
        "get",
        vs.SubjectRequestSerializer,
        many=True,
        permission="Только собственные обращения с текущими полномочиями, включая stop processing.",
    )
    register(
        vf.OwnSubjectRequests,
        "post",
        vs.SubjectRequestSerializer,
        vs.SubjectRequestSerializer,
        status=201,
        permission="Субъект или действующий проверенный представитель; срок из регламента оператора.",
    )

    register(
        m.ParentAssessmentList,
        "get",
        m.AssessmentOutput,
        many=True,
        permission="Только родитель с текущим grant assessments; только опубликованные, даже при совмещении роли тренера.",
        parameters=filters,
    )
    register(
        m.ParentProgress,
        "get",
        m.AssessmentOutput,
        many=True,
        permission="Текущий родительский доступ; только действующие опубликованные результаты, раздельно по версии и протоколу.",
        parameters=filters,
    )
    register(
        m.ParentAssessmentDetail,
        "get",
        m.AssessmentOutput,
        permission="Текущий родительский grant assessments; черновики и изменения недоступны.",
    )
