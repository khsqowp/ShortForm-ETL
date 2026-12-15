"""Pure classification helpers for yt-dlp downloader failures."""
import re

TRANSIENT_CLASSES = frozenset(('transient-rate-limit', 'transient-network'))

# Korean user-facing text per class. Access-restricted cases state that we do not bypass them.
USER_MESSAGES = {
    'audience-restricted': '연령 또는 대상 제한이 걸린 게시물입니다. 접근 제한은 우회하지 않습니다.',
    'login-required': '로그인이 필요한 게시물입니다. 접근 제한은 우회하지 않습니다.',
    'empty-media': '사이트가 빈 미디어 응답을 반환했습니다(로그인 필요 또는 비공개 가능성). 접근 제한은 우회하지 않습니다.',
    'unsupported-photo': '사진 게시물이라 영상 다운로더로 받을 수 없습니다.',
    'unsupported-url': '지원하지 않는 URL 형식이거나 해당 다운로더가 이 링크를 처리하지 못했습니다.',
    'transient-rate-limit': '사이트 요청 제한(429)으로 일시 실패했습니다. 자동 재시도합니다.',
    'transient-network': '네트워크 또는 사이트 서버의 일시 오류(타임아웃, 5xx)로 실패했습니다. 자동 재시도합니다.',
    'other': '사이트에서 공개 미디어를 제공하지 않았거나 로그인이 필요합니다. 접근 제한은 우회하지 않습니다.',
}


def classify_error(error_text):
    text = str(error_text or '').strip().casefold()
    if not text:
        return 'other'
    if "isn't available to everyone" in text or 'certain audiences' in text \
            or 'age-restricted' in text or 'age restricted' in text or 'confirm your age' in text:
        return 'audience-restricted'
    # Checked before rate limits: Instagram's "rate-limit reached or login required" means login.
    if any(s in text for s in ('login required', 'log in to', 'sign in', 'authentication required', 'private video', 'login_required')):
        return 'login-required'
    if 'empty media response' in text:
        return 'empty-media'
    if 'unsupported url' in text:
        return 'unsupported-url'
    if 'there is no video in this post' in text or 'no video in this post' in text:
        return 'unsupported-photo'
    if re.search(r'http(?: error)?\s*429|too many requests|rate.?limit', text):
        return 'transient-rate-limit'
    if re.search(r'http(?: error)?\s*5\d\d|bad gateway|service unavailable|gateway time-?out|internal server error'
                 r'|timed? ?out|connection (?:reset|refused|aborted)|network is unreachable|name or service not known'
                 r'|temporary failure in name resolution|temporarily unavailable|remote end closed|incomplete read|urlopen error', text):
        return 'transient-network'
    return 'other'


def user_message(classification):
    return USER_MESSAGES.get(classification, USER_MESSAGES['other'])
