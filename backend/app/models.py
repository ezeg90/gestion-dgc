"""Registro central de modelos.

Importar este módulo garantiza que todos los modelos queden registrados en
``Base.metadata`` (lo usan la app al arrancar y Alembic al generar migraciones).
Al agregar un modelo nuevo, sumarlo acá.
"""
from app.modules.usuarios.model import Usuario  # noqa: F401
from app.modules.clientes.model import Cliente  # noqa: F401
from app.modules.categorias.model import Categoria  # noqa: F401
from app.modules.productos.model import Producto  # noqa: F401
from app.modules.precios.model import ListaPrecios, ListaPreciosItem  # noqa: F401
from app.modules.rutas.model import Ruta, RutaParada  # noqa: F401
from app.modules.pedidos.model import Pedido, PedidoItem  # noqa: F401
from app.modules.remitos.model import Remito, RemitoPedido  # noqa: F401
from app.modules.cuentas_corrientes.model import CuentaCorriente, MovimientoCuentaCorriente  # noqa: F401
from app.modules.cheques.model import ChequeEmitido  # noqa: F401
from app.modules.proveedores.model import Proveedor, CuentaCorrienteProveedor, MovimientoCCProveedor  # noqa: F401
from app.modules.gastos.model import Gasto  # noqa: F401
from app.modules.config_negocio.model import ConfigNegocio  # noqa: F401
from app.modules.presupuestos.model import Presupuesto, PresupuestoItem  # noqa: F401
from app.modules.auditoria.model import Auditoria  # noqa: F401
from app.modules.cobros.model import Cobro  # noqa: F401
from app.modules.cheques.recibidos_model import ChequeRecibido  # noqa: F401
from app.modules.comprobantes.model import EnlaceCompartido  # noqa: F401
from app.modules.contabilidad.model import CuentaContable, Asiento, AsientoLinea  # noqa: F401
