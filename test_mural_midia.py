"""Fixtures locais de imagem e vídeo, sem mídia real."""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

import mural_midia as m


def rejeita(src, tipo, out, thumb, msg=None):
    try:
        m.compactar(src, tipo, out, thumb)
    except m.ErroMidia as e:
        if msg:
            assert msg in str(e)
    else:
        raise AssertionError("Mídia inválida foi aceita")
    assert not out.exists() and not thumb.exists()


def verificar():
    with tempfile.TemporaryDirectory() as pasta:
        p = Path(pasta)
        origem, saida, pequena = [p / s for s in ("original.bin", "processado.bin", "miniatura.bin")]
        img = Image.new("RGB", (2832, 1650), "orange")
        exif = img.getexif()
        exif[0x010f] = "Aparelho fictício"
        exif[0x0112] = 6
        img.save(origem, format="JPEG", exif=exif)
        m.compactar(origem, "foto", saida, pequena)
        with Image.open(saida) as pronta, Image.open(pequena) as thumb:
            assert pronta.format == thumb.format == "JPEG"
            assert max(pronta.size) == 1920 and max(thumb.size) <= 480
            assert saida.stat().st_size <= m.LIMITE_FOTO
            assert pronta.height > pronta.width
            assert not pronta.getexif() and not thumb.getexif()
            assert "icc_profile" not in pronta.info
        saida.unlink()
        pequena.unlink()
        # Imagem de alta frequência: o teto continua real mesmo quando JPEG 88 não cabe.
        Image.effect_noise((2600, 2000), 80).convert("RGB").save(origem, format="JPEG", quality=95)
        m.compactar(origem, "foto", saida, pequena)
        with Image.open(saida) as pronta:
            assert 480 < max(pronta.size) <= m.LADO_FOTO
            assert 0 < saida.stat().st_size <= m.LIMITE_FOTO
            print("MURAL_FOTO_DETALHE", pronta.size, saida.stat().st_size)
        saida.unlink()
        pequena.unlink()
        Image.new("RGBA", (50,50), (0,0,0,0)).save(origem, format="PNG")
        m.compactar(origem, "foto", saida, pequena)
        with Image.open(saida) as pronta:
            assert pronta.mode == "RGB" and pronta.size == (50,50)
            assert pronta.getpixel((0,0)) == (255,255,255)
        saida.unlink()
        pequena.unlink()
        # Animação enviada como foto: preserva exatamente o primeiro quadro estático.
        for formato in ("PNG", "WEBP"):
            primeiro=Image.new("RGB",(100,80),"red")
            segundo=Image.new("RGB",(100,80),"blue")
            primeiro.save(origem,format=formato,save_all=True,append_images=[segundo],duration=100,loop=0)
            with Image.open(origem) as animada:
                assert animada.is_animated
            m.compactar(origem,"foto",saida,pequena)
            with Image.open(saida) as pronta:
                assert pronta.format=="JPEG" and not getattr(pronta,"is_animated",False)
                r,g,b=pronta.getpixel((50,40));assert r>200 and b<40
                assert saida.stat().st_size<=m.LIMITE_FOTO
            saida.unlink();pequena.unlink()
        # Explicit sticker upload preserves both alpha and all moving frames.
        f1=Image.new("RGBA",(512,512));f1.paste((255,0,0,255),(100,100,200,200))
        f2=Image.new("RGBA",(512,512));f2.paste((0,0,255,255),(200,100,300,200))
        f1.putpixel((101,101),(255,0,0,254));f2.putpixel((201,101),(0,0,255,254))
        f1.save(origem,format="WEBP",save_all=True,append_images=[f2],duration=[300,400],loop=0)
        m.compactar(origem,"figurinha",saida,pequena)
        for path in (saida,pequena):
            with Image.open(path) as pronta:
                assert pronta.format=="WEBP" and pronta.n_frames==2
                tempos=[]
                for i in range(2):
                    pronta.seek(i);pronta.load();tempos.append(pronta.info["duration"])
                    assert pronta.convert("RGBA").getpixel((0,0))[3]==0
                assert tempos==[300,400],tempos
        saida.unlink();pequena.unlink()
        f1.save(origem,format="WEBP");m.compactar(origem,"figurinha",saida,pequena)
        with Image.open(saida) as pronta:assert pronta.n_frames==1 and pronta.convert("RGBA").getpixel((0,0))[3]==0
        saida.unlink();pequena.unlink()
        Image.new("RGB",(100,100)).save(origem,format="WEBP");rejeita(origem,"figurinha",saida,pequena)
        origem.write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>")
        rejeita(origem, "foto", saida, pequena)
        rejeita(origem, "video", saida, pequena)
        origem.write_bytes(b"x" * (m.TAM_MAX["foto"] + 1))
        rejeita(origem, "foto", saida, pequena, "muito grande")
        if not m.aceita_video():
            print("MURAL_FOTO_OK (sem FFmpeg; vídeo não exercitado)")
            return
        ff = m._ffmpeg()
        source = p / "phone.mov"
        subprocess.run([
            ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=blue:s=720x1480:r=30",
            "-f", "lavfi", "-i", "sine=f=423", "-t", "1", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-threads", "1", "-c:a", "aac",
            "-metadata", "location=+12.1000+022.5000/", str(source)
        ], check=True)
        m.compactar(source, "video", saida, pequena)
        dados = saida.read_bytes()
        assert dados[4:8] == b"ftyp" and 0 < dados.find(b"moov") < dados.find(b"mdat")
        assert b"+12.1000+022.5000/" not in dados
        assert b"avc1" in dados and b"mp4a" in dados
        with Image.open(pequena) as thumb:
            assert thumb.format == "JPEG" and max(thumb.size) <= 480 and thumb.height > thumb.width
        assert 0.9 <= m._duração(ff, saida, "mov") <= 1.1
        saida.unlink()
        pequena.unlink()
        longo=p / "longo.mp4"
        subprocess.run([
            ff, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=red:s=64x64:r=10",
            "-t", "60.5", "-c:v", "libx264", "-threads", "1", str(longo)
        ], check=True)
        rejeita(longo, "video", saida, pequena, "60 segundos")
        minuto=p / "minuto.mp4"
        subprocess.run([ff,"-y","-v","error","-f","lavfi","-i","testsrc2=s=320x240:r=25",
                        "-t","60","-c:v","libx264","-threads","1",str(minuto)],check=True)
        m.compactar(minuto,"video",saida,pequena)
        assert 59.9 <= m._duração(ff,saida,"mov") <= 60.05
        assert saida.stat().st_size <= m.MAX_SAIDA["video"]
        assert m.TAM_MAX["video"]==80*1024**2
        print("MURAL_FOTO_E_VIDEO_60S_OK")


if __name__ == "__main__":
    verificar()
