from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import REGIONES, MensajeContacto, Pedido, Perfil, Producto, Resena

MAX_MB = 8


class RegistroForm(UserCreationForm):
    email = forms.EmailField(required=True, label="Correo electrónico")
    first_name = forms.CharField(required=False, max_length=150, label="Nombre")
    last_name = forms.CharField(required=False, max_length=150, label="Apellido")
    verificacion = forms.IntegerField(
        label="Verificación anti-bots", min_value=0, required=True,
        help_text="Responde la suma para confirmar que eres una persona.",
        widget=forms.NumberInput(attrs={
            "inputmode": "numeric", "autocomplete": "off", "placeholder": "Escribe el resultado",
        }),
    )
    sitio_web = forms.CharField(
        required=False, label="No completar",
        widget=forms.HiddenInput(attrs={"tabindex": "-1", "autocomplete": "off"}),
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Nombre de usuario"
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "campo")

    def clean_sitio_web(self):
        if self.cleaned_data.get("sitio_web"):
            raise forms.ValidationError("No completar este campo.")
        return ""


class PerfilForm(forms.ModelForm):
    email = forms.EmailField(required=False, label="Correo electrónico")

    class Meta:
        model = Perfil
        fields = ["telefono", "region", "comuna", "direccion", "referencia"]
        widgets = {
            "direccion": forms.TextInput(attrs={"placeholder": "Ej: Av. Providencia 1234, depto 56"}),
            "referencia": forms.TextInput(attrs={"placeholder": "Entre calles, depto, oficina…"}),
            "telefono": forms.TextInput(attrs={"placeholder": "+56 9 1234 5678"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["region"].choices = [("", "Selecciona una región")] + REGIONES
        if self.instance and self.instance.pk:
            self.fields["email"].initial = self.instance.usuario.email

    def save(self, commit=True):
        perfil = super().save(commit=commit)
        if commit:
            email = self.cleaned_data.get("email", "")
            if perfil.usuario.email != email:
                perfil.usuario.email = email
                perfil.usuario.save(update_fields=["email"])
        return perfil


class DatosEnvioForm(forms.Form):
    nombre_contacto = forms.CharField(
        label="Nombre y apellido", max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name", "placeholder": "Nombre de quien recibe"}),
    )
    email_contacto = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "tu@correo.cl"}),
    )
    telefono = forms.CharField(
        label="Teléfono", max_length=30,
        widget=forms.TextInput(attrs={"autocomplete": "tel", "placeholder": "+56 9 1234 5678"}),
    )
    metodo_entrega = forms.ChoiceField(
        label="¿Cómo quieres recibir tu pedido?",
        choices=Pedido.Entrega.choices,
        initial=Pedido.Entrega.DESPACHO,
        widget=forms.RadioSelect,
    )
    region = forms.ChoiceField(
        label="Región", required=False,
        choices=[("", "Selecciona una región")] + REGIONES,
    )
    comuna = forms.CharField(
        label="Comuna", max_length=80, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Ej: Providencia"}),
    )
    direccion = forms.CharField(
        label="Dirección", max_length=200, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Calle y número", "autocomplete": "street-address"}),
    )
    referencia = forms.CharField(
        label="Referencia (opcional)", max_length=200, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Depto, oficina, entre calles…"}),
    )
    nota_cliente = forms.CharField(
        label="Nota para el pedido (opcional)", required=False, max_length=500,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Instrucciones de entrega, horario, etc."}),
    )
    acepto = forms.BooleanField(
        label="Acepto los términos y condiciones y la política de envío",
        error_messages={"required": "Debes aceptar los términos y condiciones para continuar."},
    )

    def clean(self):
        data = super().clean()
        if data.get("metodo_entrega") == Pedido.Entrega.DESPACHO:
            for campo, mensaje in (
                ("region", "Selecciona la región de despacho."),
                ("comuna", "Indica tu comuna."),
                ("direccion", "Indica calle y número."),
            ):
                if not data.get(campo):
                    self.add_error(campo, mensaje)
        return data


class ResenaForm(forms.ModelForm):
    calificacion = forms.ChoiceField(
        label="Calificación",
        choices=[
            (5, "★★★★★  Excelente"),
            (4, "★★★★☆  Muy bueno"),
            (3, "★★★☆☆  Regular"),
            (2, "★★☆☆☆  Malo"),
            (1, "★☆☆☆☆  Muy malo"),
        ],
        initial=5,
    )

    class Meta:
        model = Resena
        fields = ["calificacion", "comentario"]
        widgets = {
            "comentario": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "¿Qué te pareció el producto? Calidad, despacho, compatibilidad…",
            }),
        }

    def clean_comentario(self):
        comentario = self.cleaned_data["comentario"].strip()
        if len(comentario) < 10:
            raise forms.ValidationError("Cuéntanos un poco más (mínimo 10 caracteres).")
        return comentario


class ContactoForm(forms.ModelForm):
    class Meta:
        model = MensajeContacto
        fields = ["nombre", "email", "telefono", "asunto", "mensaje"]
        widgets = {
            "nombre": forms.TextInput(attrs={"placeholder": "Tu nombre"}),
            "email": forms.EmailInput(attrs={"placeholder": "tu@correo.cl"}),
            "telefono": forms.TextInput(attrs={"placeholder": "+56 9 1234 5678"}),
            "mensaje": forms.Textarea(attrs={
                "rows": 5,
                "placeholder": "Cuéntanos qué necesitas, idealmente con marca, modelo y número de parte.",
            }),
        }


class RolForm(forms.Form):
    rol = forms.ChoiceField(
        label="Rol del usuario", choices=Perfil.Rol.choices,
        help_text="El cambio se aplica de inmediato a los permisos del usuario.",
    )


class ProductoForm(forms.ModelForm):
    class Meta:
        model = Producto
        fields = [
            "nombre", "descripcion_corta", "descripcion", "especificaciones",
            "precio", "stock", "categoria", "marca", "pn", "imagen", "activo",
        ]
        widgets = {
            "descripcion": forms.Textarea(attrs={"rows": 6}),
            "especificaciones": forms.Textarea(attrs={"rows": 5}),
            "descripcion_corta": forms.TextInput(attrs={"placeholder": "Ej: Neumático 205/55 R16 para uso urbano"}),
            "stock": forms.NumberInput(attrs={"min": 0}),
        }

    def __init__(self, *args, permitir_activo=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not permitir_activo:
            self.fields.pop("activo", None)

    def clean_imagen(self):
        img = self.cleaned_data.get("imagen")
        if img and hasattr(img, "size") and img.size > MAX_MB * 1024 * 1024:
            raise forms.ValidationError(f"La imagen no puede pesar más de {MAX_MB} MB.")
        return img


class LineaPedidoForm(forms.Form):
    """Una línea (producto + cantidad) para crear una orden manual."""

    producto = forms.ModelChoiceField(
        queryset=Producto.objects.none(), required=False, label="Producto",
        empty_label="— Selecciona un producto —",
    )
    cantidad = forms.IntegerField(
        required=False, min_value=1, max_value=99, initial=1, label="Cantidad",
        widget=forms.NumberInput(attrs={"min": 1, "max": 99}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["producto"].queryset = Producto.objects.filter(activo=True).order_by("nombre")
        self.fields["producto"].label_from_instance = (
            lambda p: f"{p.nombre} · PN {p.pn} · stock {p.stock} · ${p.precio:,}".replace(",", ".")
        )

    def clean(self):
        data = super().clean()
        producto = data.get("producto")
        cantidad = data.get("cantidad")
        if producto and not cantidad:
            data["cantidad"] = 1
        if cantidad and not producto:
            raise forms.ValidationError("Selecciona el producto de esta línea.")
        if producto and producto.stock <= 0:
            raise forms.ValidationError(f"“{producto.nombre}” no tiene stock disponible.")
        if producto and cantidad and cantidad > producto.stock:
            raise forms.ValidationError(
                f"“{producto.nombre}” solo tiene {producto.stock} unidad(es) disponibles."
            )
        return data


LineaPedidoFormSet = forms.formset_factory(LineaPedidoForm, extra=5, max_num=20, validate_max=True)


class PedidoManualForm(forms.ModelForm):
    """Datos de una orden creada o editada internamente (venta telefónica, presencial, etc.)."""

    region = forms.ChoiceField(
        label="Región", required=False,
        choices=[("", "Selecciona una región")] + REGIONES,
    )

    class Meta:
        model = Pedido
        fields = [
            "usuario", "estado", "metodo_entrega", "nombre_contacto", "email_contacto",
            "telefono", "region", "comuna", "direccion", "referencia", "nota_cliente",
            "nota_interna", "seguimiento",
        ]
        widgets = {
            "nota_cliente": forms.Textarea(attrs={"rows": 3}),
            "nota_interna": forms.Textarea(attrs={"rows": 3}),
            "seguimiento": forms.TextInput(attrs={"placeholder": "Ej: Chilexpress 123456789"}),
            "telefono": forms.TextInput(attrs={"placeholder": "+56 9 1234 5678"}),
            "direccion": forms.TextInput(attrs={"placeholder": "Calle y número"}),
            "referencia": forms.TextInput(attrs={"placeholder": "Depto, oficina, entre calles…"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["usuario"].queryset = User.objects.order_by("username")
        self.fields["usuario"].empty_label = "— Selecciona un cliente —"
        self.fields["usuario"].label_from_instance = (
            lambda u: f"{u.get_full_name() or u.username} · {u.username} · {u.email or 'sin correo'}"
        )
        self.fields["usuario"].label = "Cliente registrado"
        self.fields["estado"].initial = Pedido.Estado.PAGADO
        if self.instance and self.instance.region:
            valores = {valor for valor, _ in self.fields["region"].choices}
            if self.instance.region not in valores:
                self.fields["region"].choices = (
                    [("", "Selecciona una región")]
                    + [(self.instance.region, self.instance.region)]
                    + REGIONES
                )

    def clean(self):
        data = super().clean()
        if data.get("metodo_entrega") == Pedido.Entrega.DESPACHO:
            for campo, mensaje in (
                ("region", "Selecciona la región de despacho."),
                ("comuna", "Indica la comuna."),
                ("direccion", "Indica calle y número."),
            ):
                if not data.get(campo):
                    self.add_error(campo, mensaje)
        return data
