import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from catalogo.models import Perfil


class Command(BaseCommand):
    """Crea el superusuario desde variables de entorno, sin necesitar Render Shell.

    Variables:
      DJANGO_SUPERUSER_USERNAME
      DJANGO_SUPERUSER_EMAIL
      DJANGO_SUPERUSER_PASSWORD
      DJANGO_SUPERUSER_RESET_PASSWORD=1  (opcional, para forzar cambio de clave)
    """

    help = "Crea el superusuario inicial usando DJANGO_SUPERUSER_* si no existe."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset-password",
            action="store_true",
            help="Actualiza la contraseña si el superusuario ya existe.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        username = os.environ.get("DJANGO_SUPERUSER_USERNAME", "").strip()
        email = os.environ.get("DJANGO_SUPERUSER_EMAIL", "").strip()
        password = os.environ.get("DJANGO_SUPERUSER_PASSWORD", "")
        reset_flag = os.environ.get("DJANGO_SUPERUSER_RESET_PASSWORD", "").strip().lower()
        reset = options["reset_password"] or reset_flag in {"1", "true", "yes", "on"}

        if not username or not password:
            self.stdout.write(self.style.WARNING(
                "bootstrap_superuser: omitido (define DJANGO_SUPERUSER_USERNAME y "
                "DJANGO_SUPERUSER_PASSWORD para crear el superusuario)."
            ))
            return

        User = get_user_model()
        usuario = User.objects.filter(username=username).first()

        if usuario is None:
            usuario = User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
            )
            self.stdout.write(self.style.SUCCESS(
                f"bootstrap_superuser: superusuario “{username}” creado."
            ))
        elif usuario.is_superuser:
            campos = []
            if email and usuario.email != email:
                usuario.email = email
                campos.append("email")
            if not usuario.is_active:
                usuario.is_active = True
                campos.append("is_active")
            if reset:
                usuario.set_password(password)
                campos.append("password")
            if campos:
                usuario.save(update_fields=campos)
                self.stdout.write(self.style.SUCCESS(
                    f"bootstrap_superuser: superusuario “{username}” actualizado ({', '.join(campos)})."
                ))
            else:
                self.stdout.write(
                    f"bootstrap_superuser: “{username}” ya existe como superusuario; sin cambios."
                )
        else:
            self.stderr.write(self.style.ERROR(
                f"bootstrap_superuser: ya existe un usuario “{username}” que no es superusuario. "
                "No se modifica para evitar escalar privilegios. Usa otro nombre."
            ))
            return

        perfil, _ = Perfil.objects.get_or_create(usuario=usuario)
        if perfil.rol != Perfil.Rol.ADMINISTRADOR:
            perfil.rol = Perfil.Rol.ADMINISTRADOR
            perfil.save(update_fields=["rol"])
