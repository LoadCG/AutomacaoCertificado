"""Validação e inserção do QR de validação em templates PowerPoint."""

from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd

from app.core.template_parser import _iterar_shapes

NOME_SLOT_QR = "Espaço para QR code"
URL_BASE_VALIDACAO = "https://www.treinamentossae.com.br/certificado/validar"
_CODIGO_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{10}$")


def normalizar_codigo(valor: object) -> str:
    """Normaliza o código Crockford para forma canônica XXXXX-XXXXX."""
    if valor is None or pd.isna(valor):
        raise ValueError("código vazio")
    texto = str(valor).strip().upper()
    if texto.count("-") > 1 or ("-" in texto and not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{5}-[0-9A-HJKMNP-TV-Z]{5}", texto)):
        raise ValueError(f"código inválido '{texto}': hífen deve separar os grupos de cinco caracteres")
    compacto = texto.replace("-", "")
    if not _CODIGO_RE.fullmatch(compacto):
        if not compacto:
            raise ValueError("código vazio")
        raise ValueError(f"código inválido '{texto}': esperado Crockford Base32 com 10 caracteres")
    return f"{compacto[:5]}-{compacto[5:]}"


def construir_url_validacao(codigo: object, url_base: str = URL_BASE_VALIDACAO) -> str:
    canonico = normalizar_codigo(codigo)
    try:
        parts = urlsplit(url_base.strip())
        host = parts.hostname
        port = parts.port
    except (AttributeError, ValueError) as exc:
        raise ValueError("URL-base de validação deve ser uma URL pública HTTPS válida.") from exc
    if (
        parts.scheme.lower() != "https"
        or not host
        or parts.username is not None
        or parts.password is not None
        or host.lower() == "localhost"
        or host.lower().endswith(".localhost")
    ):
        raise ValueError("URL-base de validação deve usar HTTPS, host público e não pode conter credenciais.")
    if any(not label or label.startswith("-") or label.endswith("-") for label in host.rstrip(".").split(".")):
        raise ValueError("URL-base de validação deve conter um host público válido.")
    if host.lower() in {"127.0.0.1", "::1"} or host.lower().startswith(("10.", "192.168.", "169.254.")):
        raise ValueError("URL-base de validação deve usar um host público.")
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "codigo"]
    query.append(("codigo", canonico))
    netloc = host
    if port is not None:
        netloc = f"{host}:{port}"
    return urlunsplit(("https", netloc, parts.path, urlencode(query), parts.fragment))


def validar_url_base(url_base: str) -> None:
    """Valida a URL-base sem precisar gerar ou conhecer um código."""
    # Código sintético local apenas para reaproveitar o parser/validador.
    construir_url_validacao("00000-00000", url_base)


def validar_codigos(dados: pd.DataFrame, coluna: str = "codigo_validacao") -> list[str]:
    if coluna not in dados.columns:
        raise ValueError(f"A planilha precisa conter a coluna obrigatória '{coluna}' para gerar QR codes.")
    codigos: list[str] = []
    vistos: set[str] = set()
    for indice, valor in enumerate(dados[coluna].tolist(), start=1):
        try:
            codigo = normalizar_codigo(valor)
        except ValueError as exc:
            raise ValueError(f"Linha {indice}: {exc} na coluna '{coluna}'.") from exc
        if codigo in vistos:
            raise ValueError(f"Linha {indice}: código duplicado '{codigo}' na coluna '{coluna}'.")
        vistos.add(codigo)
        codigos.append(codigo)
    return codigos


def localizar_slot_qr(slides):
    """Localiza o slot nomeado e exige que esteja na frente (slide 1)."""
    for numero_slide, slide in enumerate(slides, start=1):
        slot = next((shape for shape in _iterar_shapes(slide) if shape.name == NOME_SLOT_QR), None)
        if slot is not None:
            if numero_slide != 1:
                raise ValueError(f"A shape '{NOME_SLOT_QR}' deve estar no slide 1 (frente do certificado).")
            return slot
    return None


def inserir_qr_no_slot(slide, caminho_png) -> None:
    slot = next((shape for shape in _iterar_shapes(slide) if shape.name == NOME_SLOT_QR), None)
    if slot is None:
        raise ValueError(f"Template PPTX não contém a shape reservada '{NOME_SLOT_QR}'.")
    left, top, width, height = slot.left, slot.top, slot.width, slot.height
    parent = slot._element.getparent()
    parent.remove(slot._element)
    slide.shapes.add_picture(str(caminho_png), left, top, width=width, height=height)


def criar_imagem_qr(url: str, caminho_png) -> None:
    import segno

    segno.make(url).save(str(caminho_png), kind="png", scale=8, border=4, dark="black", light="white")

