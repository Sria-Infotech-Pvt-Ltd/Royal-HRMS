"""The letters HR has given to the signed-in person, for their own Documents tab. Always their own: there is no employee parameter."""
from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import IssuedLetter
from apps.accounts.views.letter_issue import _pdf
from core.pagination import paginate, paginated_data
from core.responses import error, success


def _own_letters(user):
    """Letters HR issued and sent by e-mail. One HR only printed is still HR's to hand over, and the documents of a confirmation are not kept."""
    return IssuedLetter.objects.filter(employee=user, confirmation__isnull=True).exclude(emailed_to='')


class MyLettersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        page, paginator = paginate(_own_letters(request.user).defer('pdf'), request)
        rows = [{'id': str(letter.pk), 'name': letter.letter_name, 'issued_at': letter.created_at} for letter in page.object_list]
        return success('Letters retrieved.', data=paginated_data(paginator, page, rows))


class MyLetterFileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, letter_id):
        letter = _own_letters(request.user).filter(pk=letter_id).first()
        if letter is None:
            return error('Letter not found.', http_status=status.HTTP_404_NOT_FOUND)
        return _pdf(letter.file_name, bytes(letter.pdf), 'attachment')
