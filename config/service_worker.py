
from pathlib import Path

from django.conf import settings
from django.http import FileResponse


def service_worker(request):
    file_path = Path(settings.BASE_DIR) / 'static' / 'service-worker.js'

    response = FileResponse(
        open(file_path, 'rb'),
        content_type='application/javascript'
    )

    response['Service-Worker-Allowed'] = '/'
    response['Cache-Control'] = 'no-cache'

    return response
