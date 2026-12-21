"""Rating scales (ratings, category names, score ranges and suggested increment ranges) and review templates (section
weightages and who each template is meant for). HR only (performance.manage_cycles). Nothing is deleted: a scale or
template is switched off, so appraisals that already use it keep their meaning."""
import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, first_error, success

from ..models import RatingScale, ReviewTemplate
from ..serializers_appraisal_setup import RatingScaleSerializer, ReviewTemplateSerializer
from ..services_appraisal_access import PERM_HR

logger = logging.getLogger(__name__)
DENIED = 'You do not have permission to manage appraisal settings.'


class _ConfigListView(APIView):
    permission_classes = [IsAuthenticated]
    model = None
    serializer_class = None
    created_message = 'Saved.'

    def get(self, request):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        items = self.model.objects.order_by('code')
        page, paginator = paginate(items, request, default_page_size=50)
        rows = self.serializer_class(page.object_list, many=True).data
        return success('Settings retrieved.', paginated_data(paginator, page, rows))

    def post(self, request):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        serializer = self.serializer_class(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        item = serializer.save()
        logger.info('%s %s created by user %s', self.model.__name__, item.pk, request.user.pk)
        return success(self.created_message, self.serializer_class(item).data, http_status=201)


class _ConfigDetailView(APIView):
    permission_classes = [IsAuthenticated]
    model = None
    serializer_class = None

    def patch(self, request, pk):
        if not has_perm(request.user, PERM_HR):
            return error(DENIED, http_status=403)
        item = self.model.objects.filter(pk=pk).first()
        if item is None:
            return error('Setting not found.', http_status=404)
        serializer = self.serializer_class(item, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(first_error(serializer.errors))
        serializer.save()
        logger.info('%s %s updated by user %s', self.model.__name__, item.pk, request.user.pk)
        return success('Saved.', self.serializer_class(item).data)


class RatingScaleListView(_ConfigListView):
    model = RatingScale
    serializer_class = RatingScaleSerializer
    created_message = 'Rating scale created.'


class RatingScaleDetailView(_ConfigDetailView):
    model = RatingScale
    serializer_class = RatingScaleSerializer


class ReviewTemplateListView(_ConfigListView):
    model = ReviewTemplate
    serializer_class = ReviewTemplateSerializer
    created_message = 'Review template created.'


class ReviewTemplateDetailView(_ConfigDetailView):
    model = ReviewTemplate
    serializer_class = ReviewTemplateSerializer
