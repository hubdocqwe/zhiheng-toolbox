from __future__ import annotations

import ipaddress
import json
import re
import socket
import threading
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

TIMEOUT = 10
MAX_CHARS = 5000
MAX_RESPONSE = 2 * 1024 * 1024
CACHE_LIMIT = 200

LANGUAGES = [
    ("auto", "自动检测"),
    ("zh-CN", "中文（简体）"),
    ("zh-TW", "中文（繁体）"),
    ("en", "英语"),
    ("ja", "日语"),
    ("ko", "韩语"),
    ("ru", "俄语"),
    ("fr", "法语"),
    ("de", "德语"),
    ("es", "西班牙语"),
    ("pt", "葡萄牙语"),
    ("it", "意大利语"),
    ("ar", "阿拉伯语"),
]

# Fixed upstream endpoints only.  The user text travels in the query/body, never
# in the host, so there is no user-controlled URL or redirect following here.
ALLOWED_HOSTS = {
    "translate.googleapis.com",
    "edge.microsoft.com",
    "api-edge.cognitive.microsofttranslator.com",
    "api.mymemory.translated.net",
}
_EDGE_TARGET = {"zh-CN": "zh-Hans", "zh-TW": "zh-Hant"}
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 Edg/124.0")

_lock = threading.Lock()
_cache: "OrderedDict[tuple[str, str, str], dict[str, Any]]" = OrderedDict()


class TranslateError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise TranslateError("翻译服务返回了重定向，已拒绝")


def _validate_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise TranslateError("翻译服务地址协议不安全")
    if parsed.username or parsed.password:
        raise TranslateError("翻译服务地址包含凭据")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise TranslateError("翻译服务地址不在白名单")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise TranslateError(f"翻译服务域名解析失败：{exc}") from exc
    for info in infos:
        try:
            ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise TranslateError("翻译服务解析到内网地址，已拒绝")
    return url


def _request(url: str, data: bytes | None = None,
             headers: dict[str, str] | None = None, timeout: float = TIMEOUT) -> bytes:
    safe_url = _validate_url(url)
    req = urllib.request.Request(safe_url, data=data, headers={
        "User-Agent": _UA,
        "Accept": "application/json,text/plain,*/*",
        **(headers or {}),
    })
    # A fresh opener per call keeps the no-redirect policy and is safe across
    # the worker threads used by the "auto" provider race.
    opener = urllib.request.build_opener(_NoRedirect())
    with opener.open(req, timeout=timeout) as resp:
        body = resp.read(MAX_RESPONSE + 1)
    if len(body) > MAX_RESPONSE:
        raise TranslateError("翻译服务响应过大")
    return body


def _json_request(url: str, data: bytes | None = None,
                  headers: dict[str, str] | None = None,
                  timeout: float = TIMEOUT) -> Any:
    return json.loads(_request(url, data, headers, timeout).decode("utf-8", "replace"))


def _google(text: str, source: str, target: str) -> tuple[str, str]:
    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": source or "auto",
        "tl": target,
        "dt": "t",
        "q": text,
    })
    data = _json_request("https://translate.googleapis.com/translate_a/single?" + params,
                         timeout=7)
    segments = data[0] if isinstance(data, list) and data else []
    out = "".join(str(seg[0]) for seg in segments if isinstance(seg, list) and seg and seg[0])
    if not out:
        raise TranslateError("Google 返回为空")
    detected = str(data[2]) if isinstance(data, list) and len(data) > 2 and data[2] else source
    return out, detected


def _edge(text: str, source: str, target: str) -> tuple[str, str]:
    token = _request("https://edge.microsoft.com/translate/auth", timeout=6).decode(
        "utf-8", "replace").strip()
    if not token:
        raise TranslateError("Edge 翻译令牌为空")
    edge_target = _EDGE_TARGET.get(target, target)
    url = ("https://api-edge.cognitive.microsofttranslator.com/translate?api-version=3.0&to="
           + urllib.parse.quote(edge_target))
    if source and source != "auto":
        url += "&from=" + urllib.parse.quote(source)
    body = json.dumps([{"Text": text}], ensure_ascii=False).encode("utf-8")
    data = _json_request(url, data=body, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
    }, timeout=8)
    first = data[0] if isinstance(data, list) and data else {}
    translations = first.get("translations") or []
    if not translations or not translations[0].get("text"):
        raise TranslateError("Edge 返回为空")
    detected = str((first.get("detectedLanguage") or {}).get("language") or source or "auto")
    return str(translations[0]["text"]), detected


def _guess_source(text: str) -> str:
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    if re.search(r"[\u4e00-\u9fff]", text):
        return "zh-CN"
    if re.search(r"[\u0400-\u04ff]", text):
        return "ru"
    return "en"


def _mymemory(text: str, source: str, target: str) -> tuple[str, str]:
    src = _guess_source(text) if source in ("", "auto") else source
    if src == target:
        return text, src
    if len(text) > 480:
        raise TranslateError("MyMemory 仅支持较短文本")
    params = urllib.parse.urlencode({"q": text, "langpair": f"{src}|{target}"})
    data = _json_request("https://api.mymemory.translated.net/get?" + params, timeout=10)
    status = int(data.get("responseStatus") or 0) if isinstance(data, dict) else 0
    translated = str(((data.get("responseData") or {}) if isinstance(data, dict) else {})
                     .get("translatedText") or "")
    upper = translated.upper()
    if status != 200 or not translated or "INVALID SOURCE" in upper or \
            "DISTINCT LANGUAGES" in upper or "QUERY LENGTH" in upper:
        raise TranslateError(f"MyMemory 返回异常（{status}）")
    return translated, src


def translate(text: str, source: str = "auto", target: str = "zh-CN",
              provider: str = "auto") -> dict[str, Any]:
    text = str(text or "").strip()
    if not text:
        raise TranslateError("请输入要翻译的文本")
    if len(text) > MAX_CHARS:
        raise TranslateError(f"文本过长，最多 {MAX_CHARS} 字")
    source = str(source or "auto").strip() or "auto"
    target = str(target or "zh-CN").strip() or "zh-CN"
    provider = str(provider or "auto").strip().lower()
    if provider not in {"auto", "google", "edge", "mymemory"}:
        provider = "auto"

    key = (source, target, text)
    with _lock:
        cached = _cache.get(key)
        if cached:
            _cache.move_to_end(key)
            return dict(cached, cached=True)

    providers = (["google", "edge", "mymemory"] if provider == "auto" else [provider])
    labels = {"google": "Google", "edge": "Microsoft Edge", "mymemory": "MyMemory"}
    errors: list[str] = []

    def run(name: str) -> tuple[str, str]:
        if name == "google":
            return _google(text, source, target)
        if name == "edge":
            return _edge(text, source, target)
        return _mymemory(text, source, target)

    def finish(name: str, out: str, detected: str) -> dict[str, Any]:
        result = {
            "ok": True,
            "text": out,
            "provider": name,
            "provider_label": labels.get(name, name),
            "detected": detected,
            "source": source,
            "target": target,
            "cached": False,
        }
        with _lock:
            _cache[key] = result
            _cache.move_to_end(key)
            while len(_cache) > CACHE_LIMIT:
                _cache.popitem(last=False)
        return result

    if len(providers) == 1:
        name = providers[0]
        try:
            out, detected = run(name)
            return finish(name, out, detected)
        except Exception as exc:
            raise TranslateError(
                f"翻译服务暂不可用，请检查网络后重试（{name}: {exc}）") from exc

    # Race the keyless providers: Google has the best quality but is blocked
    # on some networks; MyMemory is a reliable fallback; Edge is kept for
    # environments where its private token endpoint works.  Returning the
    # first successful result avoids serial 7-10 second timeouts.
    executor = ThreadPoolExecutor(max_workers=len(providers))
    futures = {executor.submit(run, name): name for name in providers}
    try:
        for fut in as_completed(futures, timeout=14):
            name = futures[fut]
            try:
                out, detected = fut.result()
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                continue
            for other in futures:
                if other is not fut:
                    other.cancel()
            return finish(name, out, detected)
    except Exception as exc:
        errors.append(str(exc))
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    raise TranslateError("翻译服务暂不可用，请检查网络后重试（" + "；".join(errors[:2]) + "）")


def languages() -> list[dict[str, str]]:
    return [{"id": k, "label": v} for k, v in LANGUAGES]
