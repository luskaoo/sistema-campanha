"""Compressão local de mídia do Mural. Só as cópias recriadas são publicáveis."""

import os
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from io import BytesIO
from pathlib import Path

TAM_MAX = {"foto": 12 * 1024**2, "video": 80 * 1024**2, "figurinha": 500 * 1024}
MAX_SAIDA = {"foto": 2 * 1024**2, "video": 14 * 1024**2, "figurinha": 500 * 1024}
MAX_PIXELS_FOTO = 32_000_000
LADO_FOTO = 1920
LIMITE_FOTO = 500 * 1024
MAX_PIXELS_VIDEO = 17_000_000
MENSAGEM_FOTO = "Escolha uma foto JPEG, PNG ou WebP válida."
MENSAGEM_VIDEO = "Não consegui preparar o vídeo. Tente um MP4, MOV ou WebM de até 60 segundos."
MENSAGEM_TEMPO = "O vídeo deve ter até 60 segundos."
DURACAO = re.compile(rb"(?m)^  Duration: (\d{2,3}):(\d\d):(\d\d\.\d\d), start:")
DECODIFICADORES = "h264,hevc,av1,vp9,vp8,mpeg4,mjpeg,aac,mp3,opus,vorbis,alac,pcm_s16le,pcm_s16be"


class ErroMidia(ValueError):
    pass


@lru_cache(maxsize=1)
def _ffmpeg():
    # Este ambiente é de configuração do serviço, nunca do pedido do navegador.
    try:
        import imageio_ffmpeg
        candidatos = [imageio_ffmpeg.get_ffmpeg_exe(), shutil.which("ffmpeg")]
    except (ImportError, OSError, RuntimeError):
        candidatos = [shutil.which("ffmpeg")]
    for candidato in candidatos:
        if candidato and Path(candidato).is_file():
            try:
                r = subprocess.run([candidato, "-hide_banner", "-encoders"], shell=False,
                                   capture_output=True, timeout=4, env=_ambiente())
                if r.returncode == 0 and b"libx264 " in r.stdout and b" aac " in r.stdout:
                    return str(Path(candidato).absolute())
            except (OSError, subprocess.TimeoutExpired):
                pass
    return None


def aceita_video():
    return _ffmpeg() is not None


def _ambiente():
    chaves = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LD_LIBRARY_PATH"}
    env = {k: v for k,v in os.environ.items() if k.upper() in chaves}
    env["LC_ALL"] = "C"
    return env


def _jpeg_foto(rgb, saida):
    # Preserva detalhes primeiro; reduz a resolução só se a foto exceder o orçamento.
    from PIL import Image
    lado = max(rgb.size)
    while True:
        img = rgb.copy()
        img.thumbnail((lado, lado), Image.Resampling.LANCZOS)
        for qualidade in (88, 84, 80):
            with BytesIO() as buf:
                img.save(buf, format="JPEG", quality=qualidade, optimize=True, progressive=True)
                if buf.tell() <= LIMITE_FOTO:
                    saida.write_bytes(buf.getvalue())
                    return
        # Reduz novamente a partir da fonte, jamais do JPEG anterior.
        if lado <= 480:
            raise ErroMidia("Não consegui reduzir o tamanho dessa foto.")
        lado = max(480, int(lado * .85))


def _foto(origem, saida, miniatura):
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ErroMidia("O processamento de fotos está indisponível.") from None
    try:
        with Image.open(origem, formats=["JPEG", "PNG", "WEBP"]) as bruto:
            w, h = bruto.size
            if not (0 < w <= 16000 and 0 < h <= 16000 and w * h <= MAX_PIXELS_FOTO):
                raise ErroMidia("Essa foto tem dimensões muito grandes.")
            # Fotos animadas (PNG/WebP) são publicadas como uma foto estática,
            # sem decodificar todos os quadros nem manter a animação.
            if getattr(bruto, "is_animated", False):
                bruto.seek(0)
            if bruto.format == "JPEG":
                bruto.draft("RGB", (LADO_FOTO, LADO_FOTO))
            img = ImageOps.exif_transpose(bruto)
            img.thumbnail((LADO_FOTO, LADO_FOTO), Image.Resampling.LANCZOS)
            if "A" in img.getbands() or "transparency" in img.info:
                rgba = img.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "white")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = img.convert("RGB")
            rgb.info.clear()
            _jpeg_foto(rgb, saida)
            rgb.thumbnail((480, 480), Image.Resampling.LANCZOS)
            rgb.save(miniatura, format="JPEG", quality=77, optimize=True)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ErroMidia(MENSAGEM_FOTO) from exc


def _figurinha(origem,saida,miniatura):
    """WebP pequeno e sanitizado, com todos os quadros e alfa preservados."""
    from PIL import Image
    from figurinhas import garantir_alfa_webp,validar_transparencia_webp
    try:
        with Image.open(origem,formats=["WEBP"]) as im:
            n=getattr(im,"n_frames",1)
            if im.size!=(512,512) or not 1<=n<=30:raise ErroMidia("Figurinha com formato inválido.")
            frames=[];duracoes=[]
            for i in range(n):
                im.seek(i);im.load();f=im.convert("RGBA");f.info.clear();mi,ma=f.getchannel("A").getextrema()
                if mi!=0 or ma==0:raise ErroMidia("Figurinha sem transparência válida; verifica o arquivo original.")
                frames.append(garantir_alfa_webp(f) if n>1 else f)
                if n>1:duracoes.append(int(im.info.get("duration",0)))
            if n>1 and (min(duracoes)<8 or sum(duracoes)>10000):raise ErroMidia("Duração inválida da figurinha.")
            for q in (88,75,60,45,30):
                buf=BytesIO();opts=dict(format="WEBP",quality=q,method=4)
                if n>1:opts.update(save_all=True,append_images=frames[1:],duration=duracoes,loop=0,background=(0,0,0,0))
                frames[0].save(buf,**opts)
                if buf.tell()<=MAX_SAIDA["figurinha"]:
                    data=buf.getvalue()
                    if not validar_transparencia_webp(data,n>1):continue
                    saida.write_bytes(data);miniatura.write_bytes(data);return
        raise ErroMidia("Não consegui reduzir a figurinha.")
    except (OSError,ValueError,SyntaxError,Image.DecompressionBombError) as e:
        if isinstance(e,ErroMidia):raise
        raise ErroMidia("Figurinha WebP inválida.") from None


def _formato_video(origem):
    # Só estes contêineres, e sempre entregues ao demuxer explícito, nunca playlist.
    with origem.open("rb") as f:
        h = f.read(32)
    if len(h) >= 12 and h[4:8] == b"ftyp":
        # Recusa fotos HEIF/AVIF empacotadas em ISO BMFF.
        if h[8:12] not in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif", b"avis"):
            return "mov"
    if h.startswith(b"\x1aE\xdf\xa3"):
        return "matroska"
    raise ErroMidia(MENSAGEM_VIDEO)


def _entrada(path, formato):
    return [
        "-protocol_whitelist", "file",
        "-format_whitelist", "mov,matroska,webm",
        "-codec_whitelist", DECODIFICADORES,
        "-probesize", "5000000", "-analyzeduration", "5000000",
        "-threads", "1", "-max_pixels", str(MAX_PIXELS_VIDEO), "-f", formato,
        *(["-enable_drefs", "0"] if formato == "mov" else []),
        "-i", str(path),
    ]


def _base(ffmpeg, nivel="error"):
    nice = shutil.which("nice") if os.name == "posix" else None
    return ([nice, "-n", "10"] if nice else []) + [
        ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", nivel,
        "-max_alloc", str(128 * 1024**2), "-filter_threads", "1",
    ]


def _duração(ffmpeg, caminho, formato):
    # Probe sem decodificar quadros, e sem manter stderr arbitrário em memória.
    with tempfile.TemporaryFile() as log:
        subprocess.run(_base(ffmpeg, "info") + _entrada(caminho, formato), shell=False,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log,
                       env=_ambiente(), timeout=6)
        log.seek(0)
        resultado = DURACAO.search(log.read(65536))
    if not resultado:
        raise ErroMidia(MENSAGEM_VIDEO)
    h, m, s = resultado.groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def _rodar(cmd, timeout):
    p = subprocess.run(cmd, shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env=_ambiente(), timeout=timeout)
    if p.returncode:
        raise ErroMidia(MENSAGEM_VIDEO)


def _video(origem, saida, miniatura):
    ffmpeg = _ffmpeg()
    if not ffmpeg:
        raise ErroMidia("O processamento de vídeos está indisponível.")
    fmt = _formato_video(origem)
    try:
        duracao = _duração(ffmpeg, origem, fmt)
        if duracao <= 0:
            raise ErroMidia(MENSAGEM_VIDEO)
        if duracao > 60:
            raise ErroMidia(MENSAGEM_TEMPO)
        _rodar(_base(ffmpeg) + _entrada(origem, fmt) + [
            "-map", "0:V:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1",
            "-vf", "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
            "-fpsmax", "30", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "veryfast",
            "-threads", "1", "-crf", "26", "-maxrate", "1400k", "-bufsize", "1400k",
            "-c:a", "aac", "-ac", "2", "-b:a", "96k",
            "-movflags", "+faststart", "-t", "60.2", "-fs", str(MAX_SAIDA["video"]),
            "-f", "mp4", str(saida),
        ], 100)
        # A duração da cópia, sem metadados do arquivo original, confirma o limite.
        duracao_saida = _duração(ffmpeg, saida, "mov")
        # Um frame de vídeo ou pacote AAC pode terminar até ~1 frame após o limite.
        if duracao_saida <= 0 or duracao_saida < duracao - .25:
            raise ErroMidia(MENSAGEM_VIDEO)
        if duracao_saida > 60.05:
            raise ErroMidia(MENSAGEM_TEMPO)
        _rodar(_base(ffmpeg) + _entrada(saida, "mov") + [
            "-map", "0:V:0", "-map_metadata", "-1", "-frames:v", "1",
            "-vf", "scale=w='min(480,iw)':h='min(480,ih)':force_original_aspect_ratio=decrease",
            "-threads", "1", "-q:v", "5", "-update", "1", "-f", "image2", str(miniatura),
        ], 8)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ErroMidia(MENSAGEM_VIDEO) from exc


def compactar(origem: Path, tipo: str, saida: Path, miniatura: Path) -> None:
    """Recria mídia; só deixa as duas saídas quando toda a validação termina."""
    origem, saida, miniatura = map(lambda p: Path(p).absolute(), (origem, saida, miniatura))
    if tipo not in TAM_MAX or len({origem, saida, miniatura}) != 3:
        raise ErroMidia("Tipo de mídia inválido.")
    if saida.exists() or miniatura.exists():
        raise ErroMidia("Não consegui guardar essa publicação.")
    try:
        if not origem.is_file() or not 0 < origem.stat().st_size <= TAM_MAX[tipo]:
            raise ErroMidia("O arquivo está vazio ou é muito grande.")
        if tipo == "foto":
            _foto(origem, saida, miniatura)
        elif tipo == "figurinha":
            _figurinha(origem, saida, miniatura)
        else:
            _video(origem, saida, miniatura)
        if not (0 < saida.stat().st_size <= MAX_SAIDA[tipo] and 0 < miniatura.stat().st_size <= 512 * 1024):
            raise ErroMidia("Não consegui reduzir o tamanho desse arquivo.")
    except (ErroMidia, OSError, ValueError) as exc:
        saida.unlink(missing_ok=True)
        miniatura.unlink(missing_ok=True)
        if isinstance(exc, ErroMidia):
            raise
        raise ErroMidia(MENSAGEM_FOTO if tipo == "foto" else MENSAGEM_VIDEO) from exc
