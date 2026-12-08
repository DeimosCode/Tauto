import os
import shutil
import tempfile
import time
from io import BytesIO, StringIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import (
    MAX_IMAGENES_PRODUCTO,
    Categoria,
    ImagenProducto,
    Marca,
    Pedido,
    Perfil,
    Producto,
    Resena,
)


def imagen_png(nombre="foto.png", color=(200, 80, 30)):
    buffer = BytesIO()
    Image.new("RGB", (320, 320), color).save(buffer, format="PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


# En tests no se ejecuta collectstatic: usamos el storage simple para {% static %}.
STORAGES_TEST = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=STORAGES_TEST)
class TiendaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.categoria = Categoria.objects.create(nombre="Neumáticos")
        cls.marca = Marca.objects.create(nombre="Marca Test")
        cls.vendedor = User.objects.create_user("vendedor", password="clave12345")
        cls.jefe = User.objects.create_user("jefe", password="clave12345", is_staff=True)
        cls.administrador = User.objects.create_user("administrador", password="clave12345")
        cls.cliente = User.objects.create_user("cliente", password="clave12345")
        cls.superusuario = User.objects.create_superuser("root", "root@test.cl", "clave12345")

        for usuario, rol in (
            (cls.vendedor, Perfil.Rol.VENDEDOR),
            (cls.jefe, Perfil.Rol.JEFE),
            (cls.administrador, Perfil.Rol.ADMINISTRADOR),
            (cls.superusuario, Perfil.Rol.ADMINISTRADOR),
        ):
            perfil = usuario.perfil
            perfil.rol = rol
            perfil.save(update_fields=["rol"])

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def crear_producto(self, pn="PN-1", con_imagen=False, stock=10):
        return Producto.objects.create(
            nombre="Producto de prueba",
            descripcion_corta="Descripción breve",
            descripcion="Descripción larga",
            precio=10000,
            stock=stock,
            categoria=self.categoria,
            marca=self.marca,
            pn=pn,
            imagen=imagen_png("portada.png") if con_imagen else "",
        )

    def test_galeria_limite_de_cinco_imagenes(self):
        producto = self.crear_producto(con_imagen=True)
        for i in range(MAX_IMAGENES_PRODUCTO - 1):
            ImagenProducto.objects.create(producto=producto, imagen=imagen_png(f"g{i}.png"))
        self.assertEqual(producto.imagenes.count(), 4)
        self.assertEqual(len(producto.galeria), 5)
        with self.assertRaises(ValidationError):
            ImagenProducto.objects.create(producto=producto, imagen=imagen_png("extra.png"))

    def test_eliminar_producto_borra_portada_y_galeria(self):
        producto = self.crear_producto(con_imagen=True)
        galeria = ImagenProducto.objects.create(producto=producto, imagen=imagen_png("g.png"))
        storage = producto.imagen.storage
        portada = producto.imagen.name
        foto = galeria.imagen.name
        self.assertTrue(storage.exists(portada))
        self.assertTrue(storage.exists(foto))

        producto.delete()

        self.assertFalse(storage.exists(portada))
        self.assertFalse(storage.exists(foto))

    def test_borrado_masivo_de_producto_borra_portada(self):
        producto = self.crear_producto(con_imagen=True, pn="MASIVO-1")
        storage = producto.imagen.storage
        portada = producto.imagen.name
        self.assertTrue(storage.exists(portada))

        Producto.objects.filter(pk=producto.pk).delete()

        self.assertFalse(storage.exists(portada))

    def test_reemplazar_portada_borra_archivo_anterior(self):
        producto = self.crear_producto(con_imagen=True, pn="REEMPLAZO-1")
        storage = producto.imagen.storage
        portada_anterior = producto.imagen.name

        producto.imagen = imagen_png("nueva.png", color=(10, 100, 200))
        producto.save()
        portada_nueva = producto.imagen.name

        self.assertNotEqual(portada_anterior, portada_nueva)
        self.assertFalse(storage.exists(portada_anterior))
        self.assertTrue(storage.exists(portada_nueva))

    def test_eliminar_imagen_de_galeria_borra_archivo(self):
        producto = self.crear_producto(pn="GALERIA-1")
        galeria = ImagenProducto.objects.create(producto=producto, imagen=imagen_png("g.png"))
        storage = galeria.imagen.storage
        archivo = galeria.imagen.name
        self.assertTrue(storage.exists(archivo))

        galeria.delete()

        self.assertFalse(storage.exists(archivo))

    def test_cliente_no_puede_entrar_a_gestion(self):
        self.client.force_login(self.cliente)
        respuesta = self.client.get("/gestion/pedidos/")
        self.assertEqual(respuesta.status_code, 302)

    def test_staff_puede_marcar_pedido_listo(self):
        pedido = Pedido.objects.create(
            usuario=self.cliente, total=10000, subtotal=10000, buy_order="ORDEN123",
        )
        self.client.force_login(self.jefe)
        respuesta = self.client.post(
            f"/gestion/pedidos/{pedido.pk}/estado/",
            {"estado": Pedido.Estado.LISTO, "next": "/gestion/pedidos/"},
        )
        pedido.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(pedido.estado, Pedido.Estado.LISTO)
        self.assertEqual(pedido.responsable, self.jefe)

    def test_vendedor_gestiona_pedidos_pero_no_usuarios(self):
        pedido = Pedido.objects.create(
            usuario=self.cliente, total=10000, subtotal=10000, buy_order="ORDENVEND",
        )
        self.client.force_login(self.vendedor)
        self.assertEqual(self.client.get("/gestion/pedidos/").status_code, 200)
        self.assertEqual(self.client.get("/gestion/usuarios/").status_code, 302)
        self.assertEqual(self.client.get("/producto/nuevo/").status_code, 200)
        self.assertEqual(self.client.get("/gestion/").status_code, 200)
        self.assertEqual(self.client.get("/gestion/productos/").status_code, 200)
        respuesta = self.client.post(
            f"/gestion/pedidos/{pedido.pk}/estado/",
            {"estado": Pedido.Estado.PREPARANDO},
        )
        pedido.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(pedido.estado, Pedido.Estado.PREPARANDO)

    def test_vendedor_no_puede_eliminar_producto(self):
        producto = self.crear_producto()
        self.client.force_login(self.vendedor)
        self.assertEqual(self.client.get(f"/producto/{producto.pk}/borrar/").status_code, 302)

    def test_administrador_habilita_e_inhabilita_producto(self):
        producto = self.crear_producto()
        self.client.force_login(self.administrador)
        respuesta = self.client.post(
            f"/gestion/productos/{producto.pk}/estado/",
            {"next": "/gestion/productos/"},
        )
        producto.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertFalse(producto.activo)
        self.client.post(f"/gestion/productos/{producto.pk}/estado/")
        producto.refresh_from_db()
        self.assertTrue(producto.activo)

    def test_vendedor_actualiza_stock(self):
        producto = self.crear_producto(stock=0)
        self.client.force_login(self.vendedor)
        respuesta = self.client.post(
            f"/gestion/productos/{producto.pk}/stock/",
            {"stock": 7, "next": "/gestion/productos/"},
        )
        producto.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(producto.stock, 7)

    def test_jefe_no_administra_usuarios(self):
        self.client.force_login(self.jefe)
        self.assertEqual(self.client.get("/gestion/usuarios/").status_code, 302)

    def test_administrador_revisa_usuarios_y_cambia_rol(self):
        promovido = User.objects.create_user("promovido", password="clave12345")
        self.client.force_login(self.administrador)
        self.assertEqual(self.client.get("/gestion/usuarios/").status_code, 200)
        respuesta = self.client.post(
            f"/gestion/usuarios/{promovido.pk}/rol/",
            {"rol": Perfil.Rol.JEFE},
        )
        promovido.perfil.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(promovido.perfil.rol, Perfil.Rol.JEFE)

    def test_administrador_restaura_direccion_desde_pedido(self):
        self.cliente.perfil.direccion = ""
        self.cliente.perfil.comuna = ""
        self.cliente.perfil.save()
        Pedido.objects.create(
            usuario=self.cliente, total=15000, subtotal=15000, buy_order="ORDENREST",
            telefono="999", region="Valparaíso", comuna="Viña del Mar",
            direccion="Calle 123", referencia="Depto 4",
        )
        self.client.force_login(self.administrador)
        respuesta = self.client.post(f"/gestion/usuarios/{self.cliente.pk}/restaurar/")
        self.cliente.perfil.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.cliente.perfil.direccion, "Calle 123")
        self.assertEqual(self.cliente.perfil.comuna, "Viña del Mar")

    def test_solo_superusuario_entra_al_admin_de_django(self):
        self.client.force_login(self.jefe)  # es is_staff, pero no superusuario
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.client.force_login(self.superusuario)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_login_de_cuenta_interna_redirige_al_panel(self):
        respuesta = self.client.post(
            "/login/", {"username": "jefe", "password": "clave12345"}
        )
        self.assertRedirects(respuesta, reverse("panel"))

    def test_login_de_cliente_redirige_a_la_tienda(self):
        respuesta = self.client.post(
            "/login/", {"username": "cliente", "password": "clave12345"}
        )
        self.assertRedirects(respuesta, reverse("lista"))

    def test_resena_requiere_ingreso(self):
        producto = self.crear_producto()
        respuesta = self.client.post(
            f"/producto/{producto.pk}/resena/",
            {"calificacion": 5, "comentario": "Muy buen producto."},
        )
        self.assertEqual(Resena.objects.count(), 0)
        self.assertEqual(respuesta.status_code, 302)

    def test_healthz_responde_ok(self):
        respuesta = self.client.get("/healthz/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {"status": "ok"})

    def test_bootstrap_superuser_desde_variables_de_entorno(self):
        entorno = {
            "DJANGO_SUPERUSER_USERNAME": "bootstrap_admin",
            "DJANGO_SUPERUSER_EMAIL": "bootstrap@test.cl",
            "DJANGO_SUPERUSER_PASSWORD": "ClaveMuySegura2026",
        }
        with patch.dict(os.environ, entorno, clear=False):
            call_command("bootstrap_superuser", stdout=StringIO())
            # Segunda ejecución: no debe duplicarlo ni cambiar la clave.
            call_command("bootstrap_superuser", stdout=StringIO())

        usuario = User.objects.get(username="bootstrap_admin")
        self.assertTrue(usuario.is_superuser)
        self.assertTrue(usuario.is_staff)
        self.assertEqual(usuario.email, "bootstrap@test.cl")
        self.assertTrue(usuario.check_password("ClaveMuySegura2026"))
        self.assertEqual(usuario.perfil.rol, Perfil.Rol.ADMINISTRADOR)
        self.assertEqual(User.objects.filter(username="bootstrap_admin").count(), 1)

    def test_bootstrap_superuser_no_promueve_usuario_comun(self):
        entorno = {
            "DJANGO_SUPERUSER_USERNAME": self.cliente.username,
            "DJANGO_SUPERUSER_PASSWORD": "ClaveMuySegura2026",
        }
        with patch.dict(os.environ, entorno, clear=False):
            call_command("bootstrap_superuser", stdout=StringIO(), stderr=StringIO())
        self.cliente.refresh_from_db()
        self.assertFalse(self.cliente.is_superuser)

    @patch("catalogo.views.webpay.crear", return_value=("https://webpay.test", "TOKEN"))
    def test_checkout_retiro_sin_direccion(self, _webpay):
        producto = self.crear_producto()
        self.client.force_login(self.cliente)
        self.client.post(f"/carrito/agregar/{producto.pk}/", {"cantidad": 2})
        respuesta = self.client.post("/pagar/", {
            "nombre_contacto": "Cliente Test",
            "email_contacto": "cliente@test.cl",
            "telefono": "999999999",
            "metodo_entrega": "retiro",
            "region": "",
            "comuna": "",
            "direccion": "",
            "referencia": "",
            "nota_cliente": "",
            "acepto": "on",
        })
        pedido = Pedido.objects.get()
        producto.refresh_from_db()
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(pedido.metodo_entrega, Pedido.Entrega.RETIRO)
        self.assertEqual(pedido.costo_envio, 0)
        self.assertEqual(pedido.total, 20000)
        self.assertTrue(pedido.stock_descontado)
        self.assertEqual(producto.stock, 8)

    @patch("catalogo.views.webpay.crear", return_value=("https://webpay.test", "TOKEN"))
    def test_anulacion_restaura_stock(self, _webpay):
        producto = self.crear_producto(stock=10)
        self.client.force_login(self.cliente)
        self.client.post(f"/carrito/agregar/{producto.pk}/", {"cantidad": 2})
        self.client.post("/pagar/", {
            "nombre_contacto": "Cliente Test",
            "email_contacto": "cliente@test.cl",
            "telefono": "999999999",
            "metodo_entrega": "retiro",
            "region": "",
            "comuna": "",
            "direccion": "",
            "referencia": "",
            "nota_cliente": "",
            "acepto": "on",
        })
        pedido = Pedido.objects.get()
        producto.refresh_from_db()
        self.assertEqual(producto.stock, 8)

        self.client.force_login(self.administrador)
        self.client.post(
            f"/gestion/pedidos/{pedido.pk}/estado/", {"estado": Pedido.Estado.ANULADO}
        )
        pedido.refresh_from_db()
        producto.refresh_from_db()
        self.assertEqual(pedido.estado, Pedido.Estado.ANULADO)
        self.assertFalse(pedido.stock_descontado)
        self.assertEqual(producto.stock, 10)

    def test_checkout_sin_stock_no_crea_pedido(self):
        producto = self.crear_producto(stock=1)
        self.client.force_login(self.cliente)
        self.client.post(f"/carrito/agregar/{producto.pk}/", {"cantidad": 1})
        producto.stock = 0
        producto.save(update_fields=["stock"])
        respuesta = self.client.post("/pagar/", {
            "nombre_contacto": "Cliente Test",
            "email_contacto": "cliente@test.cl",
            "telefono": "999999999",
            "metodo_entrega": "retiro",
            "region": "",
            "comuna": "",
            "direccion": "",
            "referencia": "",
            "nota_cliente": "",
            "acepto": "on",
        })
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Pedido.objects.count(), 0)

    def test_vendedor_crea_orden_manual(self):
        producto = self.crear_producto(stock=5)
        self.client.force_login(self.vendedor)
        datos = {
            "usuario": self.cliente.pk,
            "estado": Pedido.Estado.PAGADO,
            "metodo_entrega": "retiro",
            "nombre_contacto": "Cliente Manual",
            "email_contacto": "manual@test.cl",
            "telefono": "999",
            "region": "",
            "comuna": "",
            "direccion": "",
            "referencia": "",
            "nota_cliente": "",
            "nota_interna": "",
            "seguimiento": "",
            "lineas-TOTAL_FORMS": "5",
            "lineas-INITIAL_FORMS": "0",
            "lineas-MIN_NUM_FORMS": "0",
            "lineas-MAX_NUM_FORMS": "20",
        }
        for i in range(5):
            datos[f"lineas-{i}-producto"] = ""
            datos[f"lineas-{i}-cantidad"] = ""
        datos["lineas-0-producto"] = producto.pk
        datos["lineas-0-cantidad"] = "2"
        respuesta = self.client.post("/gestion/pedidos/nuevo/", datos)
        pedido = Pedido.objects.get()
        producto.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(pedido.total, 20000)
        self.assertEqual(pedido.items.count(), 1)
        self.assertEqual(pedido.items.first().cantidad, 2)
        self.assertEqual(pedido.responsable, self.vendedor)
        self.assertTrue(pedido.stock_descontado)
        self.assertEqual(producto.stock, 3)

        datos["estado"] = Pedido.Estado.PREPARANDO
        datos["nota_interna"] = "Actualizada por vendedor"
        respuesta = self.client.post(f"/gestion/pedidos/{pedido.pk}/editar/", datos)
        pedido.refresh_from_db()
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(pedido.estado, Pedido.Estado.PREPARANDO)
        self.assertEqual(pedido.nota_interna, "Actualizada por vendedor")
        producto.refresh_from_db()
        self.assertEqual(producto.stock, 3)

    def test_registro_exige_captcha(self):
        self.client.get("/registro/")
        session = self.client.session
        respuesta_correcta = session["registro_captcha"]["respuesta"]
        session["registro_inicio"] = time.time() - 5
        session.save()
        datos = {
            "username": "nuevo_cliente",
            "email": "nuevo@test.cl",
            "first_name": "Ana",
            "last_name": "Pérez",
            "password1": "ClaveSegura2026",
            "password2": "ClaveSegura2026",
            "verificacion": respuesta_correcta,
        }
        respuesta = self.client.post("/registro/", datos)
        self.assertEqual(respuesta.status_code, 302)
        self.assertTrue(User.objects.filter(username="nuevo_cliente").exists())

    def test_registro_con_captcha_incorrecto_no_crea_usuario(self):
        self.client.get("/registro/")
        session = self.client.session
        session["registro_inicio"] = time.time() - 5
        session.save()
        datos = {
            "username": "bot_fallido",
            "email": "bot@test.cl",
            "password1": "ClaveSegura2026",
            "password2": "ClaveSegura2026",
            "verificacion": 999,
        }
        respuesta = self.client.post("/registro/", datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(User.objects.filter(username="bot_fallido").exists())

    def test_captcha_se_renueva_y_limpia_al_fallar_registro(self):
        import re

        primera = self.client.get("/registro/")
        pregunta_1 = re.search(r"¿Cuánto es \d+ \+ \d+\?", primera.content.decode()).group(0)

        # Provocamos un error de usuario duplicado con una respuesta correcta.
        session = self.client.session
        session["registro_inicio"] = time.time() - 5
        session.save()
        respuesta_correcta = session["registro_captcha"]["respuesta"]
        datos = {
            "username": self.cliente.username,
            "email": "duplicado@test.cl",
            "password1": "ClaveSegura2026",
            "password2": "ClaveSegura2026",
            "verificacion": respuesta_correcta,
        }
        respuesta = self.client.post("/registro/", datos)
        html = respuesta.content.decode()
        pregunta_2 = re.search(r"¿Cuánto es \d+ \+ \d+\?", html).group(0)

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotEqual(pregunta_1, pregunta_2)
        self.assertIn('name="verificacion" id="id_verificacion"', html)
        self.assertIn('value=""', html)
        # El error del usuario aparece después de su campo, no en una alerta superior.
        self.assertIn("id_username", html)
        self.assertIn("Ya existe", html)
        self.assertNotIn("errores-form", html)
        indice_campo = html.find('name="username"')
        indice_error = html.find("Ya existe")
        self.assertLess(indice_campo, indice_error)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_envia_correo(self):
        self.cliente.email = "cliente@test.cl"
        self.cliente.save(update_fields=["email"])
        mail.outbox = []
        respuesta = self.client.post("/password-reset/", {"email": "cliente@test.cl"})
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/reset/", mail.outbox[0].body)
