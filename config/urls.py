from django.contrib import admin
from django.urls import path
from blackline.views import (
    inicio, servicios, citas, disponibilidad_citas,
    productos, contacto, checkout, resenas,
    registro, iniciar_sesion, cerrar_sesion
)
from blackline.views import (
    inicio, servicios, citas, productos, contacto, checkout, resenas,
    registro, iniciar_sesion, cerrar_sesion,
    historial_pedidos, historial_citas, cancelar_cita
)
from blackline.views import mis_puntos
urlpatterns = [
    path('mis-compras/', historial_pedidos, name='historial_pedidos'),
    path('mis-puntos/', mis_puntos, name='mis_puntos'),
    path('mis-citas/', historial_citas, name='historial_citas'),
    path('cancelar-cita/<int:cita_id>/', cancelar_cita, name='cancelar_cita'),
    path('registro/', registro, name='registro'),
    path('login/', iniciar_sesion, name='login'),
    path('logout/', cerrar_sesion, name='logout'),
    path('admin/', admin.site.urls),

    path('', inicio, name='inicio'),
    path('servicios/', servicios, name='servicios'),
    path('citas/', citas, name='citas'),
    path(
        'citas/disponibilidad/',
        disponibilidad_citas,
        name='disponibilidad_citas'
    ),
    path('productos/', productos, name='productos'),
    path('contacto/', contacto, name='contacto'),
    path('checkout/', checkout, name='checkout'),
    path('resenas/', resenas, name='resenas'),
]