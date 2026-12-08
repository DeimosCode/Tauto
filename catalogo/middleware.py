from django.contrib import messages
from django.shortcuts import redirect

from .permisos import es_interno


class AdminSoloSuperusuarioMiddleware:
    """Cierra el admin de Django a cualquier usuario autenticado que no sea superusuario."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith("/admin/") and request.user.is_authenticated:
            if not request.user.is_superuser:
                messages.error(
                    request,
                    "El admin de Django está reservado al superusuario. Usa el panel interno.",
                )
                return redirect("panel" if es_interno(request.user) else "lista")
        return self.get_response(request)
