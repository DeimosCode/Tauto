from django import template

register = template.Library()


@register.filter
def clp(valor):
    """Formatea un entero como peso chileno: 11000 -> $11.000"""
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return valor
    return "$" + f"{numero:,}".replace(",", ".")


@register.filter
def estrellas(valor):
    """Devuelve el rango 1..5 para pintar estrellas."""
    return range(1, 6)


@register.filter
def redondear(valor):
    try:
        return int(round(float(valor)))
    except (TypeError, ValueError):
        return 0


@register.simple_tag(takes_context=True)
def querystring(context, **kwargs):
    """Conserva los filtros actuales al cambiar de página: ?page=2&q=..."""
    params = context["request"].GET.copy()
    for clave, valor in kwargs.items():
        if valor in (None, ""):
            params.pop(clave, None)
        else:
            params[clave] = valor
    return params.urlencode()
