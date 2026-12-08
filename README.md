# Mi Tienda — tienda online de repuestos

Tienda construida con Django 5.2. Incluye catálogo con búsqueda y filtros, galería de hasta
5 imágenes por producto, **stock e inventario**, carrito, checkout con despacho o retiro,
pago vía Webpay Plus, cuenta de cliente con dirección, historial de pedidos, reseñas y un
panel interno con roles para vendedor, jefe y administrador.

## Puesta en marcha local

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

- Tienda: http://127.0.0.1:8000/
- Admin: http://127.0.0.1:8000/admin/

Crea primero **Categorías** y **Marcas** en el admin y luego agrega productos.
Cualquiera puede registrarse como cliente; los roles internos administran la tienda.
El **superusuario** es la única cuenta que puede entrar al admin de Django.

## Roles internos

| Rol | Productos | Stock | Pedidos | Usuarios | Admin de Django |
| --- | :---: | :---: | :---: | :---: | :---: |
| Vendedor | Sí | Sí | Crear, editar y ver | No | No |
| Jefe | Sí | Sí | Crear, editar y ver | No | No |
| Administrador | Sí, habilita/inhabilita | Sí | Todo | Sí | No |
| Superusuario | Todo | Todo | Todo | Todo | Sí |

- Los roles se asignan en **`/gestion/usuarios/`** (administrador o superusuario) o desde el
  perfil del usuario en el admin de Django. `is_staff` ya no otorga acceso al admin.
- **Vendedor:** publica productos, actualiza stock, crea órdenes manuales y gestiona pedidos.
  No ve usuarios ni puede inhabilitar productos.
- **Jefe:** igual que el vendedor, además puede eliminar productos.
- **Administrador:** acceso completo a productos, inventario, pedidos y usuarios. Puede
  inhabilitar/habilitar productos, revisar cuentas, cambiar roles, desactivar o reactivar
  usuarios y **restaurar teléfono y dirección** desde el último pedido con despacho.
- **Superusuario:** acceso total, incluido `/admin/`. Es la única cuenta con acceso al admin de Django.

Rutas internas:

| Ruta | Acceso |
| --- | --- |
| `/gestion/` | Vendedor, jefe, administrador y superusuario |
| `/gestion/productos/` | Vendedor, jefe, administrador y superusuario |
| `/gestion/pedidos/` | Vendedor, jefe, administrador y superusuario |
| `/gestion/pedidos/nuevo/` | Vendedor, jefe, administrador y superusuario |
| `/gestion/pedidos/<id>/editar/` | Vendedor, jefe, administrador y superusuario |
| `/gestion/usuarios/` | Administrador y superusuario |

Al iniciar sesión, una cuenta interna es redirigida automáticamente a `/gestion/`.
Los roles internos no ven los menús de cliente (Mis pedidos, Mi carrito, Seguir comprando).

## Personalización de la tienda

Los datos del negocio se configuran en `tienda/settings.py` o por variables de entorno:

```env
SITE_NAME=Mi Tienda
SITE_TAGLINE=Repuestos y accesorios para tu auto
SITE_EMAIL=ventas@mitienda.cl
SITE_PHONE=+56 9 1234 5678
SITE_WHATSAPP=56912345678
SITE_ADDRESS=Av. Siempre Viva 1234, Santiago
SITE_HOURS=Lun a Vie 9:00–18:00 · Sáb 10:00–14:00
```

- **Logo:** reemplaza `static/img/logo.svg` (también se usa como favicon `static/img/favicon.svg`).
  El nombre y eslogan se muestran junto al logo; no están incrustados en la imagen.
- **Envíos:** `ENVIO_COSTO` (por defecto 3.990) y `ENVIO_GRATIS_DESDE` (por defecto 50.000).
  Retiro en tienda siempre es gratis. El costo se suma al total recién en el checkout.
- **Páginas institucionales:** los textos de términos, envíos, devoluciones y nosotros están en
  `templates/paginas/`. Revísalos con un abogado antes de publicar.

## Productos e imágenes

- Cada producto tiene **portada + galería**. El máximo es **5 imágenes en total**
  (portada + hasta 4 adicionales). El límite se valida en el formulario, en el admin y en el modelo.
- Se aceptan JPG, PNG y WebP de hasta 8 MB. Cada imagen se reorienta y comprime
  automáticamente a WebP al subirse.
- En el formulario de producto (`/producto/nuevo/` y `/producto/<id>/editar/`) se pueden
  seleccionar varias imágenes a la vez; en el admin hay un inline de galería.
- La descripción corta aparece en las tarjetas; la descripción completa y las
  especificaciones (una por línea) se muestran en la ficha del producto.

## Stock e inventario

- Cada producto tiene un campo **Stock disponible**. Se puede editar desde el formulario del
  producto o directamente en **`/gestion/productos/`** (tabla con actualización rápida).
- Al iniciar una compra o crear una orden manual, el stock se **reserva/descuenta** dentro de
  una transacción. Si el pago se rechaza o la orden se anula, el stock se devuelve automáticamente.
- Una orden pendiente de pago mantiene el stock reservado. Si el cliente abandona el pago,
  el jefe o administrador puede anular la orden desde la gestión para liberar el stock.
- El carrito no permite agregar más unidades que el stock disponible, y el checkout vuelve a
  validar el stock antes de crear la orden.
- Los productos sin stock siguen visibles, pero muestran “Sin stock” y no permiten comprar.
- **Solo el administrador y el superusuario pueden inhabilitar/habilitar productos.** Al
  inhabilitarlo, deja de mostrarse en la tienda; el stock y los pedidos históricos se conservan.
- Los productos que existían al aplicar la migración de inventario parten con **10 unidades**;
  ajústalos desde la gestión de productos.

## Pedidos y estados

| Estado | Significado |
| --- | --- |
| Pendiente de pago | Se creó el pedido, falta confirmar Webpay |
| Pagado | Pago autorizado, por preparar |
| En preparación | El equipo está alistando el pedido |
| Listo para retirar / despachar | El cliente ya puede retirar o sale a despacho |
| Enviado | En camino (con número de seguimiento opcional) |
| Entregado | Pedido recibido |
| Rechazado / Anulado | Pago no completado o anulado |

- El cliente ve sus pedidos en `/pedidos/` con filtros por estado y una línea de tiempo.
- El vendedor, jefe o administrador gestiona todo desde **`/gestion/pedidos/`**: busca por
  pedido, cliente, correo o usuario, filtra por estado y responsable, cambia el estado y marca
  si la orden está lista. Al actualizar un pedido queda registrado como **responsable interno**.
- **Órdenes manuales:** en `/gestion/pedidos/nuevo/` se puede registrar una venta presencial,
  telefónica o por WhatsApp para un cliente registrado, seleccionando productos y cantidades.
  El stock se descuenta al guardar. Los productos de una orden manual no se editan después
  (para evitar descuadres de stock); se editan datos, estado, entrega y notas, o se anula y
  se crea una nueva.
- También puede gestionarse desde el detalle del pedido o desde el admin de Django (superusuario).
- Al confirmarse el pago, el carrito se vacía y se registra la dirección de entrega.

## Cuenta, registro y checkout

- Al registrarse se crea automáticamente un **perfil** con teléfono y dirección
  (región, comuna, calle, referencia) editable en `/cuenta/`.
- El registro de clientes incluye **verificación anti-bots**: pregunta matemática aleatoria
  que se renueva después de cada intento fallido, campo trampa (honeypot), vencimiento de
  10 minutos y bloqueo de envíos instantáneos. Los errores se muestran junto al campo
  correspondiente.
- **Recuperación de contraseña por correo:** `/password-reset/`. El enlace llega al correo
  registrado y permite crear una nueva contraseña. En desarrollo el correo se imprime en la
  consola del `runserver`; en producción configura SMTP (ver más abajo).
- El checkout pide los datos de contacto y entrega, precargados desde el perfil,
  permite despacho a domicilio o retiro en tienda y exige aceptar términos y política de envío.
- Los montos y el stock se calculan y validan siempre en el servidor.

## Reseñas y contacto

- Los clientes autenticados pueden dejar una reseña por producto (calificación 1–5 + comentario).
  Se puede moderar desde el admin (`aprobada`).
- `/resenas/` muestra el promedio, la distribución de estrellas y las opiniones publicadas.
- El formulario de `/contacto/` guarda los mensajes en el admin (modelo `MensajeContacto`).

## Rutas principales

| Ruta | Descripción |
| --- | --- |
| `/` | Portada con buscador, categorías y catálogo |
| `/producto/<id>/` | Ficha con galería, especificaciones y reseñas |
| `/carrito/` | Carrito con botón “seguir comprando” |
| `/pagar/` | Datos de entrega y pago |
| `/pedidos/` · `/pedidos/<id>/` | Pedidos del cliente y detalle |
| `/cuenta/` | Perfil y dirección |
| `/gestion/` | Panel interno según el rol |
| `/gestion/productos/` | Productos, stock y visibilidad |
| `/gestion/pedidos/` | Tabla de pedidos (vendedor/jefe/administrador) |
| `/gestion/pedidos/nuevo/` · `/gestion/pedidos/<id>/editar/` | Órdenes manuales |
| `/gestion/usuarios/` | Usuarios, roles y restauración (administrador) |
| `/password-reset/` · `/reset/<uid>/<token>/` | Recuperación de contraseña por correo |
| `/healthz/` | Health check para Render (app + base de datos) |
| `/quienes-somos/` · `/como-comprar/` · `/resenas/` · `/contacto/` | Páginas de contenido |
| `/terminos-y-condiciones/` · `/politica-de-envio/` · `/cambios-y-devoluciones/` | Legales |

## Despliegue en Render

El proyecto ya incluye `render.yaml`, `build.sh`, `Procfile`, `.python-version`, PostgreSQL
(`psycopg`) y un health check en `/healthz/`.

### Opción rápida: blueprint

1. Sube el proyecto a un repositorio de GitHub/GitLab.
2. En Render elige **New → Blueprint** y conecta el repositorio.
3. Render detecta `render.yaml` y crea:
   - el servicio web `tienda`,
   - la base de datos PostgreSQL `tienda-db`,
   - `SECRET_KEY` generada automáticamente,
   - `DATABASE_URL` conectada a la base.
4. Configura las variables **DJANGO_SUPERUSER_USERNAME**, **DJANGO_SUPERUSER_EMAIL** y
   **DJANGO_SUPERUSER_PASSWORD** (el blueprint te las pedirá). El build crea el superusuario
   automáticamente; no necesitas Render Shell.
5. Espera el deploy. El build ejecuta `build.sh`:
   `pip install -r requirements.txt`, `collectstatic`, `migrate` y
   `python manage.py bootstrap_superuser`.
6. Abre `https://tu-servicio.onrender.com/admin/` e ingresa con esas credenciales.
   Luego crea categorías, marcas y productos.

Ajusta en **Environment** los datos de la tienda, correo, R2 y Webpay según corresponda.
El blueprint usa `plan: free` para partir; los servicios y bases gratuitas se suspenden o
vencen, así que para producción cámbialo a `starter` o superior.

### Crear el superusuario sin Render Shell

Render Shell no está incluido en el plan gratuito. La alternativa es crear el superusuario
durante el build con variables de entorno:

```env
DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_EMAIL=tu-correo@dominio.cl
DJANGO_SUPERUSER_PASSWORD=una-clave-larga-y-segura
```

El comando `python manage.py bootstrap_superuser`:

- crea el superusuario solo si no existe,
- no duplica ni cambia la contraseña en despliegues posteriores,
- asigna automáticamente el rol **Administrador**,
- no hace nada si faltan las variables.

En Render:

1. Ve a **Environment** del servicio.
2. Agrega las tres variables.
3. Ejecuta **Manual Deploy → Deploy latest commit** (o vuelve a desplegar).
4. Revisa los logs del build: debe aparecer
   `bootstrap_superuser: superusuario “admin” creado.`
5. Ingresa a `/admin/`.

Si ya tienes el servicio desplegado, basta con agregar las variables y hacer un nuevo deploy;
no necesitas borrar la base.

Si olvidaste la contraseña, agrega temporalmente:

```env
DJANGO_SUPERUSER_RESET_PASSWORD=1
```

y vuelve a desplegar. Después quita esa variable. Cuando ya confirmaste el acceso, elimina
`DJANGO_SUPERUSER_PASSWORD` del panel de Render; el superusuario seguirá existiendo.

Si el nombre ya está ocupado por un usuario normal, el comando se niega a promoverlo para
evitar escalar privilegios. Usa otro `DJANGO_SUPERUSER_USERNAME`.

### Opción manual

1. Crea una base **PostgreSQL** en Render y copia su **Internal Database URL**.
2. Crea un **Web Service** conectado al repositorio:
   - Runtime: `Python 3.12`
   - Build Command: `bash build.sh`
   - Start Command:
     ```bash
     gunicorn tienda.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120
     ```
   - Health Check Path: `/healthz/`
3. Configura las variables de entorno:

```env
DEBUG=0
SECRET_KEY=<clave larga aleatoria>
DATABASE_URL=<Internal Database URL de Render>
ALLOWED_HOSTS=tu-servicio.onrender.com,tudominio.cl,www.tudominio.cl
CSRF_TRUSTED_ORIGINS=https://tu-servicio.onrender.com,https://tudominio.cl,https://www.tudominio.cl
SECURE_SSL_REDIRECT=1

SITE_NAME=Mi Tienda
SITE_EMAIL=ventas@mitienda.cl
SITE_PHONE=+56 9 1234 5678
SITE_ADDRESS=Av. Siempre Viva 1234, Santiago

# Correo (obligatorio para recuperar contraseñas)
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.tuproveedor.cl
EMAIL_PORT=587
EMAIL_HOST_USER=usuario
EMAIL_HOST_PASSWORD=clave
EMAIL_USE_TLS=1
DEFAULT_FROM_EMAIL=ventas@mitienda.cl

# Superusuario inicial (se crea en el build, sin Shell)
DJANGO_SUPERUSER_USERNAME=admin
DJANGO_SUPERUSER_EMAIL=tu-correo@dominio.cl
DJANGO_SUPERUSER_PASSWORD=una-clave-larga-y-segura
```

`RENDER_EXTERNAL_HOSTNAME` se agrega automáticamente a `ALLOWED_HOSTS` y
`CSRF_TRUSTED_ORIGINS`, pero si usas un dominio propio debes agregarlo explícitamente.

### Imágenes en Render

El disco de un Web Service de Render es **efímero**: las imágenes subidas se pierden al
redeployar o reiniciar. Configura Cloudflare R2 para conservarlas:

```env
R2_BUCKET=tu-bucket
R2_ENDPOINT=https://<account>.r2.cloudflarestorage.com
R2_ACCESS_KEY=...
R2_SECRET_KEY=...
R2_PUBLIC_DOMAIN=img.tudominio.cl
```

`R2_PUBLIC_DOMAIN` debe ser un dominio público asociado al bucket (o un dominio personalizado).
Sin R2, la tienda funciona, pero las imágenes nuevas no sobreviven a los despliegues.

Al eliminar o reemplazar una imagen (portada o galería) desde la tienda o el admin, el archivo
también se elimina del R2. Esto cubre el borrado individual, el borrado masivo de productos y
el reemplazo de la portada. El token de R2 debe tener permiso de **Object Read & Write**
(incluye `DeleteObject`). Si el bucket tiene *versioning* activado, el objeto se marca como
eliminado pero las versiones anteriores pueden seguir ocupando espacio hasta que apliques una
política de ciclo de vida.

### Base de datos y datos iniciales

- Las migraciones se ejecutan en cada build con `python manage.py migrate`.
- El `db.sqlite3` local **no se sube** a Render. Debes crear el superusuario y volver a cargar
  categorías, marcas y productos desde el admin o mediante un fixture.
- Si necesitas migrar datos desde SQLite, puedes usar `dumpdata`/`loaddata`, pero revisa que
  los IDs y las rutas de imágenes no entren en conflicto.

### Webpay en producción

- El blueprint deja `TBK_ENV=integration` por defecto.
- Para cobros reales configura `TBK_ENV=production`, `TBK_COMMERCE_CODE` y `TBK_API_KEY`.
- La URL de retorno `/webpay/retorno/` debe ser accesible por HTTPS en el dominio público.

### Health check

`GET /healthz/` responde `200 {"status":"ok"}` si la aplicación y la base de datos están
operativas, o `503` si la base no responde. Es la ruta configurada en `render.yaml`.

En desarrollo (`DEBUG=1`) el correo se imprime en la consola del `runserver`; en Render
necesitas SMTP para que funcione la recuperación de contraseña.

## Webpay Plus

- Requiere **Python 3.12+** (lo exige `transbank-sdk`). Tras actualizar: `pip install -r requirements.txt`.
- Por defecto usa el ambiente de integración (tarjetas de prueba, sin cobros reales). Las tarjetas
  de prueba están en transbankdevelopers.cl.
- Para producción: `TBK_ENV=production`, `TBK_COMMERCE_CODE=<tu código>`, `TBK_API_KEY=<tu llave>`
  (las entrega Transbank al validar tu comercio).
- La URL de retorno es `/webpay/retorno/` y debe ser accesible desde internet por HTTPS en producción.
