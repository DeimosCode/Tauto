from django.urls import path

from . import views

urlpatterns = [
    # Catálogo
    path("", views.lista, name="lista"),
    path("producto/nuevo/", views.producto_crear, name="producto_crear"),
    path("producto/<int:pk>/", views.detalle, name="detalle"),
    path("producto/<int:pk>/editar/", views.producto_editar, name="producto_editar"),
    path("producto/<int:pk>/borrar/", views.producto_borrar, name="producto_borrar"),
    path("producto/<int:pk>/resena/", views.resena_crear, name="resena_crear"),
    path("imagen/<int:pk>/borrar/", views.imagen_borrar, name="imagen_borrar"),

    # Carrito y pago
    path("carrito/", views.carrito_ver, name="carrito"),
    path("carrito/agregar/<int:pk>/", views.carrito_agregar, name="carrito_agregar"),
    path("carrito/actualizar/<int:pk>/", views.carrito_actualizar, name="carrito_actualizar"),
    path("carrito/quitar/<int:pk>/", views.carrito_quitar, name="carrito_quitar"),
    path("pagar/", views.checkout, name="checkout"),
    path("webpay/retorno/", views.webpay_retorno, name="webpay_retorno"),

    # Cuenta y pedidos
    path("cuenta/", views.perfil, name="perfil"),
    path("pedidos/", views.mis_pedidos, name="mis_pedidos"),
    path("pedidos/<int:pk>/", views.pedido_detalle, name="pedido_detalle"),

    # Gestión interna (según rol)
    path("gestion/", views.panel, name="panel"),
    path("gestion/productos/", views.gestion_productos, name="gestion_productos"),
    path("gestion/productos/<int:pk>/estado/", views.producto_estado, name="producto_estado"),
    path("gestion/productos/<int:pk>/stock/", views.producto_stock, name="producto_stock"),
    path("gestion/pedidos/", views.gestion_pedidos, name="gestion_pedidos"),
    path("gestion/pedidos/nuevo/", views.pedido_crear, name="pedido_crear"),
    path("gestion/pedidos/<int:pk>/editar/", views.pedido_editar, name="pedido_editar"),
    path("gestion/pedidos/<int:pk>/estado/", views.pedido_estado, name="pedido_estado"),
    path("gestion/usuarios/", views.gestion_usuarios, name="gestion_usuarios"),
    path("gestion/usuarios/<int:pk>/", views.gestion_usuario, name="gestion_usuario"),
    path("gestion/usuarios/<int:pk>/rol/", views.usuario_rol, name="usuario_rol"),
    path("gestion/usuarios/<int:pk>/estado/", views.usuario_estado, name="usuario_estado"),
    path("gestion/usuarios/<int:pk>/restaurar/", views.usuario_restaurar, name="usuario_restaurar"),

    # Páginas institucionales
    path("quienes-somos/", views.quienes_somos, name="quienes_somos"),
    path("como-comprar/", views.como_comprar, name="como_comprar"),
    path("resenas/", views.resenas, name="resenas"),
    path("contacto/", views.contacto, name="contacto"),
    path("terminos-y-condiciones/", views.terminos, name="terminos"),
    path("politica-de-envio/", views.envios, name="envios"),
    path("cambios-y-devoluciones/", views.devoluciones, name="devoluciones"),
]
