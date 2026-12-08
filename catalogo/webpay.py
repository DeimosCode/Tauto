"""Integración con Webpay Plus usando el SDK oficial (transbank-sdk, Python 3.12+).

Si una futura versión del SDK cambia los nombres, solo tienes que tocar este archivo.
"""
from django.conf import settings
from transbank.common.integration_api_keys import IntegrationApiKeys
from transbank.common.integration_commerce_codes import IntegrationCommerceCodes
from transbank.common.integration_type import IntegrationType
from transbank.common.options import WebpayOptions
from transbank.webpay.webpay_plus.transaction import Transaction


def _transaccion():
    if settings.TBK_ENV == "production":
        opciones = WebpayOptions(settings.TBK_COMMERCE_CODE, settings.TBK_API_KEY, IntegrationType.LIVE)
    else:  # credenciales públicas de pruebas de Transbank
        opciones = WebpayOptions(
            IntegrationCommerceCodes.WEBPAY_PLUS, IntegrationApiKeys.WEBPAY, IntegrationType.TEST
        )
    return Transaction(opciones)


def crear(buy_order, session_id, monto, return_url):
    """Devuelve (url, token) para redirigir al cliente a Webpay."""
    r = _transaccion().create(buy_order, session_id, monto, return_url)
    return r["url"], r["token"]


def confirmar(token):
    """Confirma la transacción después de que el cliente paga. Solo se puede llamar una vez por token."""
    return _transaccion().commit(token)
