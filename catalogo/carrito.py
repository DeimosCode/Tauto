from .models import Producto

SESSION_KEY = "carrito"
MAX_POR_PRODUCTO = 99


class Carrito:
    """Carrito guardado en la sesión: {id_producto: cantidad}. Los precios siempre se leen de la BD."""

    def __init__(self, request):
        self.session = request.session
        self.data = self.session.setdefault(SESSION_KEY, {})

    def _guardar(self):
        self.session.modified = True

    def agregar(self, pk, cantidad=1):
        """Agrega unidades sin superar el stock. Devuelve cuántas se agregaron realmente."""
        pk = str(pk)
        producto = Producto.objects.filter(pk=pk, activo=True).only("stock").first()
        if producto is None or producto.stock <= 0:
            return 0
        anterior = self.data.get(pk, 0)
        nuevo = min(anterior + cantidad, producto.stock, MAX_POR_PRODUCTO)
        self.data[pk] = nuevo
        self._guardar()
        return max(0, nuevo - anterior)

    def fijar(self, pk, cantidad):
        pk = str(pk)
        producto = Producto.objects.filter(pk=pk, activo=True).only("stock").first()
        if cantidad <= 0 or producto is None or producto.stock <= 0:
            self.data.pop(pk, None)
        else:
            self.data[pk] = min(cantidad, producto.stock, MAX_POR_PRODUCTO)
        self._guardar()

    def quitar(self, pk):
        self.data.pop(str(pk), None)
        self._guardar()

    def vaciar(self):
        self.data.clear()
        self._guardar()

    def items(self):
        productos = Producto.objects.filter(pk__in=self.data.keys(), activo=True).select_related("marca")
        items = []
        for p in productos:
            cant = self.data[str(p.pk)]
            items.append({
                "producto": p,
                "cantidad": cant,
                "subtotal": p.precio * cant,
                "stock": p.stock,
                "sin_stock": p.stock <= 0,
                "excede_stock": cant > p.stock,
            })
        return items

    @staticmethod
    def total(items):
        return sum(i["subtotal"] for i in items)
