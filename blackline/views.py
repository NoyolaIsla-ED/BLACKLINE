import json
import time
from decimal import Decimal

from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.contrib.auth import login, authenticate, logout
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required
from .correos import enviar_confirmacion_cita, enviar_confirmacion_pedido, nota_correo
from .forms import CitaForm, ResenaForm, RegistroForm
from .models import BARBEROS, HORAS, Cita, Pedido, PedidoItem, Producto, Resena, Servicio
from .models import ClienteFidelidad
RESENAS_POR_PAGINA = 9

def inicio(request):
    visibles = Resena.objects.filter(visible=True)
    resumen = visibles.aggregate(promedio=Avg('calificacion'), total=Count('id'))
    return render(request, 'blackline/index.html', {
        'servicios': Servicio.objects.filter(activo=True),
        'resenas_inicio': visibles.filter(calificacion__gte=4)[:3],
        'promedio_resenas': resumen['promedio'] or 0,
        'total_resenas': resumen['total'],
    })

def servicios(request):
    return render(request, 'blackline/servicios.html', {
        'servicios': Servicio.objects.filter(activo=True),
    })

@require_http_methods(['GET', 'POST'])
def disponibilidad_citas(request):
    barbero = request.GET.get('barbero')
    fecha = request.GET.get('fecha')

    if not barbero or not fecha:
        return JsonResponse({
            'ok': False,
            'mensaje': 'Selecciona un barbero y una fecha.'
        }, status=400)

    ocupadas = Cita.objects.filter(
        barbero=barbero,
        fecha=fecha
    ).exclude(
        estado='CANCELADA'
    ).values_list('hora', flat=True)

    return JsonResponse({
        'ok': True,
        'ocupadas': [hora.strftime('%H:%M') for hora in ocupadas]
    })
def citas(request):
    if request.method == 'POST':
        form = CitaForm(request.POST)
        if form.is_valid():
            cita = form.save(commit=False)
            if request.user.is_authenticated:
                cita.cliente = request.user
            cita.save()
            enviado = enviar_confirmacion_cita(cita)
            return JsonResponse({
                'ok': True,
                'mensaje': (
                    f'âœ“ Â¡Listo, {cita.nombre}! Tu cita de {cita.servicio.nombre} con {cita.barbero} '
                    f'quedÃ³ registrada para el {cita.fecha:%d/%m/%Y} a las {cita.hora}. '
                    f'{nota_correo(enviado, cita.correo)}'
                ),
            })
        errores = [e for lista in form.errors.values() for e in lista]
        return JsonResponse({'ok': False, 'errores': errores}, status=400)

    return render(request, 'blackline/citas.html', {
        'servicios': Servicio.objects.filter(activo=True),
        'barberos': [b[0] for b in BARBEROS],
        'horas': [h[0] for h in HORAS],
    })

def productos(request):
    return render(request, 'blackline/productos.html', {
        'productos': Producto.objects.filter(activo=True),
    })

def contacto(request):
    return render(request, 'blackline/contacto.html')

@require_POST
def checkout(request):
    """Registra pedidos con direcciÃ³n de envÃ­o y pago."""

    def fallo(*errores):
        return JsonResponse({'ok': False, 'errores': list(errores)}, status=400)



    try:
        datos = json.loads(request.body)

        nombre = str(datos.get('nombre', '')).strip()
        correo = str(datos.get('correo', '')).strip()
        telefono = str(datos.get('telefono', '')).strip()
        direccion = str(datos.get('direccion', '')).strip()
        colonia = str(datos.get('colonia', '')).strip()
        municipio = str(datos.get('municipio', '')).strip()
        codigo_postal = str(datos.get('codigo_postal', '')).strip()
        metodo_pago = str(datos.get('metodo_pago', '')).strip().upper()

        cantidades = {}

        for it in datos.get('items') or []:
            pid, qty = int(it['id']), int(it['qty'])

            if qty < 1 or qty > 20:
                return fallo('Cada producto debe tener entre 1 y 20 piezas.')

            cantidades[pid] = cantidades.get(pid, 0) + qty

    except (ValueError, TypeError, KeyError, AttributeError):
        return fallo('No se pudo leer tu carrito. Recarga la pÃ¡gina e intenta de nuevo.')

    if not nombre or len(nombre) > 120:
        return fallo('Escribe tu nombre.')

    try:
        validate_email(correo)
    except ValidationError:
        return fallo('Escribe un correo vÃ¡lido.')

    if not telefono or len(telefono) > 30:
        return fallo('Escribe un telÃ©fono vÃ¡lido.')

    if not direccion or not colonia or not municipio or not codigo_postal:
        return fallo('Completa todos los datos de tu direcciÃ³n de envÃ­o.')

    if metodo_pago not in ['TARJETA', 'TRANSFERENCIA', 'EFECTIVO']:
        return fallo('Selecciona un mÃ©todo de pago vÃ¡lido.')

    if len(direccion) > 200 or len(colonia) > 120 or len(municipio) > 120 or len(codigo_postal) > 10:
        return fallo('Alguno de tus datos de envÃ­o es demasiado largo.')

    if not cantidades:
        return fallo('Tu carrito estÃ¡ vacÃ­o.')

    productos = {
        p.id: p
        for p in Producto.objects.filter(activo=True, id__in=cantidades)
    }

    if len(productos) != len(cantidades):
        return fallo('AlgÃºn producto ya no estÃ¡ disponible. VacÃ­a el carrito y vuelve a intentarlo.')

    if any(q > 20 for q in cantidades.values()):
        return fallo('No puedes comprar mÃ¡s de 20 piezas del mismo producto.')

    with transaction.atomic():
        total = sum(
            (productos[i].precio * q for i, q in cantidades.items()),
            Decimal('0')
        )

        pedido = Pedido.objects.create(
            cliente=request.user if request.user.is_authenticated else None,
            nombre=nombre,
            correo=correo,
            telefono=telefono,
            direccion=direccion,
            colonia=colonia,
            municipio=municipio,
            codigo_postal=codigo_postal,
            total=total,
            estado_pago='PAGADO' if metodo_pago == 'TARJETA' else 'PENDIENTE',
            metodo_pago=metodo_pago,
        )

        PedidoItem.objects.bulk_create([
            PedidoItem(
                pedido=pedido,
                producto=productos[i],
                nombre=productos[i].nombre,
                precio=productos[i].precio,
                cantidad=q
            )
            for i, q in cantidades.items()
        ])
        if pedido.cliente and pedido.estado_pago == 'PAGADO':
            fidelidad, creado = ClienteFidelidad.objects.get_or_create(
                cliente=pedido.cliente
            )

            puntos_ganados = int(total // Decimal('10'))
            fidelidad.puntos += puntos_ganados
            fidelidad.save(update_fields=['puntos'])

    enviado = enviar_confirmacion_pedido(pedido)


    return JsonResponse({
        'ok': True,
        'mensaje': (
            f'Â¡Gracias, {nombre}! Tu pedido #{pedido.pk} por '
            f'${total:,.2f} se registrÃ³ correctamente. '
            f'{nota_correo(enviado, correo)}'
        ),
    })
@login_required
def historial_pedidos(request):
    pedidos = Pedido.objects.filter(
        cliente=request.user
    ).order_by('-creado')

    return render(request, 'blackline/historial_pedidos.html', {
        'pedidos': pedidos
    })


@login_required
def mis_puntos(request):
    fidelidad, creado = ClienteFidelidad.objects.get_or_create(
        cliente=request.user
    )

    return render(request, 'blackline/mis_puntos.html', {
        'fidelidad': fidelidad
    })
    return render(request, 'blackline/mis_puntos.html', {
        'fidelidad': fidelidad
    })
@login_required

def historial_citas(request):
    citas_cliente = Cita.objects.filter(
        cliente=request.user
    ).select_related('servicio').order_by('-fecha', '-hora')

    return render(request, 'blackline/historial_citas.html', {
        'citas': citas_cliente
    })
@login_required
def cancelar_cita(request, cita_id):
    if request.method == 'POST':
        cita = Cita.objects.filter(
            id=cita_id,
            cliente=request.user
        ).first()

        if cita and cita.estado in [Cita.PENDIENTE, Cita.CONFIRMADA]:
            cita.estado = Cita.CANCELADA
            cita.save()

    return redirect('historial_citas')
SEGUNDOS_ENTRE_RESENAS = 60


def resenas(request):
    """Muestra las reseÃ±as visibles con sus estadÃ­sticas y recibe reseÃ±as nuevas."""
    form = ResenaForm()
    if request.method == 'POST':
        if request.POST.get('web'):  # campo trampa: solo los bots lo llenan
            return redirect('resenas')
        ahora = time.time()
        if ahora - request.session.get('ultima_resena', 0) < SEGUNDOS_ENTRE_RESENAS:
            messages.error(request, 'Espera un momento antes de enviar otra reseÃ±a.')
            return redirect('resenas')
        form = ResenaForm(request.POST)
        if form.is_valid():
            form.save()
            request.session['ultima_resena'] = ahora
            messages.success(request, 'Â¡Gracias por tu reseÃ±a! Ya aparece en la pÃ¡gina.')
            return redirect('resenas')

    visibles = Resena.objects.filter(visible=True).select_related('servicio')
    resumen = visibles.aggregate(promedio=Avg('calificacion'), total=Count('id'))
    total = resumen['total']
    cuentas = {r['calificacion']: r['n'] for r in visibles.values('calificacion').annotate(n=Count('id'))}
    distribucion = [
        {'estrellas': n, 'cantidad': cuentas.get(n, 0),
         'porcentaje': round(cuentas.get(n, 0) * 100 / total) if total else 0}
        for n in (5, 4, 3, 2, 1)
    ]
    pagina = Paginator(visibles, RESENAS_POR_PAGINA).get_page(request.GET.get('page'))
    return render(request, 'blackline/resenas.html', {
        'form': form,
        'servicios': Servicio.objects.filter(activo=True),
        'pagina': pagina,
        'total': total,
        'promedio': resumen['promedio'] or 0,
        'promedio_entero': round(resumen['promedio'] or 0),
        'distribucion': distribucion,
    })
def registro(request):
    if request.user.is_authenticated:
        return redirect('inicio')

    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            usuario = form.save()
            login(request, usuario)
            messages.success(request, 'Â¡Tu cuenta BLACKLINE se creÃ³ correctamente!')
            return redirect('inicio')
    else:
        form = RegistroForm()

    return render(request, 'blackline/registro.html', {'form': form})


def iniciar_sesion(request):
    if request.user.is_authenticated:
        return redirect('inicio')

    if request.method == 'POST':
        usuario = authenticate(
            request,
            username=request.POST.get('username'),
            password=request.POST.get('password')
        )

        if usuario is not None:
            login(request, usuario)
            messages.success(request, 'Â¡Bienvenido a BLACKLINE!')
            return redirect('inicio')

        messages.error(request, 'Usuario o contraseÃ±a incorrectos.')

    return render(request, 'blackline/login.html')


def cerrar_sesion(request):
    if request.method == 'POST':
        logout(request)
        messages.success(request, 'Cerraste sesiÃ³n correctamente.')

    return redirect('inicio')
