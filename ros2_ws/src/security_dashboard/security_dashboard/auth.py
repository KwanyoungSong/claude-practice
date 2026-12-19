"""간단한 비밀번호 로그인: 서명된 세션 쿠키 (표준 라이브러리).

비밀번호가 비어 있으면 인증 없이 동작 (같은 Wi-Fi 안에서만 쓸 때).
서명 키는 ~/.patrol/dashboard_secret 에 저장 → 서버를 재시작해도 로그인 유지.
"""
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path
from typing import Optional

COOKIE = 'patrol_session'


def load_secret(path='~/.patrol/dashboard_secret') -> bytes:
    p = Path(path).expanduser()
    if p.exists():
        return p.read_bytes()
    p.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(key)
    return key


class Auth:
    def __init__(self, password: str, secret: bytes, max_age_days: float = 30.0):
        self.password = password or ''
        self.secret = secret
        self.max_age = int(max_age_days * 86400)

    @property
    def enabled(self) -> bool:
        return bool(self.password)

    def check_password(self, given: str) -> bool:
        return self.enabled and hmac.compare_digest(given.encode(), self.password.encode())

    def make_token(self, now: Optional[float] = None) -> str:
        exp = int((time.time() if now is None else now) + self.max_age)
        return f'{exp}.{self._sign(str(exp))}'

    def verify(self, token: Optional[str], now: Optional[float] = None) -> bool:
        if not self.enabled:
            return True
        if not token or '.' not in token:
            return False
        exp, sig = token.split('.', 1)
        if not exp.isdigit() or not hmac.compare_digest(sig, self._sign(exp)):
            return False
        return int(exp) > (time.time() if now is None else now)

    def _sign(self, payload: str) -> str:
        # 비밀번호도 키에 섞어서, 비밀번호를 바꾸면 기존 세션이 모두 무효화되게 함
        key = self.secret + self.password.encode()
        return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()
