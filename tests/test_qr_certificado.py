from pathlib import Path
from queue import Queue

import pandas as pd
import pytest
from pptx import Presentation
from pptx.util import Inches

from app.core.qr_certificado import (
    construir_url_validacao,
    normalizar_codigo,
    validar_codigos,
    inserir_qr_no_slot,
    NOME_SLOT_QR,
)


def test_codigo_canonical_hifenado_e_url_codificada():
    codigo = normalizar_codigo(" abcde-fghjk ")
    assert codigo == "ABCDE-FGHJK"
    url = construir_url_validacao(codigo, "https://example.com/certificado/validar")
    assert url == "https://example.com/certificado/validar?codigo=ABCDE-FGHJK"


@pytest.mark.parametrize(
    "base",
    [
        "http://example.com/validar",
        "https://user:secret@example.com/validar",
        "https:///validar",
    ],
)
def test_url_base_exige_https_host_e_sem_credenciais(base):
    with pytest.raises(ValueError, match="HTTPS"):
        construir_url_validacao("ABCDE-FGHJK", base)


@pytest.mark.parametrize("codigo", ["ABCDEFGHIU", "ABCDE-L2345", "ABCDE-FGHJ", "ABCDE--FGHJK"])
def test_rejeita_codigo_invalido(codigo):
    with pytest.raises(ValueError):
        normalizar_codigo(codigo)


def test_codigos_ausentes_vazios_duplicados_e_invalidos_falham():
    with pytest.raises(ValueError, match="codigo_validacao"):
        validar_codigos(pd.DataFrame({"Nome": ["A"]}))
    for values, match in [([""], "vazio"), (["ABCDE-FGHJK", " abcdefghjk "], "duplicado"), (["inválido"], "inválido")]:
        with pytest.raises(ValueError, match=match):
            validar_codigos(pd.DataFrame({"codigo_validacao": values}))


def test_insere_imagem_no_slot_preservando_bounds_e_outros_shapes(tmp_path: Path):
    from segno import make

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1))
    box.name = NOME_SLOT_QR
    bounds = (box.left, box.top, box.width, box.height)
    other = slide.shapes.add_textbox(Inches(4), Inches(1), Inches(2), Inches(1))
    other.text = "Código {{CODIGO_CERTIFICADO}}"
    png = tmp_path / "qr.png"
    make("test").save(png, scale=8, border=4, kind="png", dark="black", light="white")
    inserir_qr_no_slot(slide, png)
    images = [shape for shape in slide.shapes if shape.shape_type == 13]
    assert len(images) == 1
    assert (images[0].left, images[0].top, images[0].width, images[0].height) == bounds
    assert any(shape.has_text_frame and "{{CODIGO_CERTIFICADO}}" in shape.text for shape in slide.shapes)


def test_geracao_com_qr_e_codigo_visivel(template_qr, tmp_path):
    from app.core.certificate_engine import gerar_lote

    data = pd.DataFrame({"Nome": ["Alice"], "codigo_validacao": ["ABCDE-FGHJK"]})
    gerar_lote(template_qr, data, {"{{NOME}}": "Nome"}, tmp_path, Queue(), url_base_qr="https://example.com/validar")
    out = next(tmp_path.glob("*.pptx"))
    prs = Presentation(out)
    slide = prs.slides[0]
    assert sum(shape.shape_type == 13 for shape in slide.shapes) == 1
    assert any(shape.has_text_frame and "ABCDE-FGHJK" in shape.text for shape in slide.shapes)


def test_url_base_invalida_falha_no_preflight_sem_criar_saida(template_qr, tmp_path):
    from app.core.certificate_engine import gerar_lote

    destino = tmp_path / "nao_deve_existir"
    data = pd.DataFrame({"codigo_validacao": ["ABCDE-FGHJK"]})
    with pytest.raises(ValueError, match="HTTPS"):
        gerar_lote(template_qr, data, {}, destino, Queue(), url_base_qr="http://example.com/validar")
    assert not destino.exists()


def test_url_base_config_persiste(tmp_path, monkeypatch):
    from app.utils.config import Config

    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("app.utils.config.DIRETORIO_DADOS", config_dir)
    monkeypatch.setattr("app.utils.config.ARQUIVO_CONFIG", config_file)
    config = Config(url_base_qr="https://validacao.example.org/certificado")
    config.salvar()
    assert Config.carregar().url_base_qr == "https://validacao.example.org/certificado"


def test_csv_preserva_codigo_com_zeros_letras_e_vazio(tmp_path):
    from app.core.data_loader import carregar_planilha

    csv = tmp_path / "sae.csv"
    csv.write_text("Nome,codigo_validacao\nAna,01234-ABCDE\nBia,\n", encoding="utf-8")
    dados = carregar_planilha(csv)
    assert dados["codigo_validacao"].iloc[0] == "01234-ABCDE"
    assert dados["codigo_validacao"].iloc[1] == ""


def test_qr_png_decodifica_url_esperada(tmp_path):
    from segno import make
    from app.core.qr_certificado import criar_imagem_qr

    pytest.importorskip("cv2")
    import cv2
    from PIL import Image

    url = construir_url_validacao("ABCDE-FGHJK")
    png = tmp_path / "qr.png"
    criar_imagem_qr(url, png)
    img = cv2.imread(str(png))
    decoded, points, _ = cv2.QRCodeDetector().detectAndDecode(img)
    assert decoded == url
