import redis
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.config.config import REDIS_URL
from app.common.logger import get_logger

logger = get_logger(__name__)

# how many requests allowed per window
MAX_REQUESTS = 5

# time window in seconds
TIME_WINDOW = 60


class RateLimitMiddleware(BaseHTTPMiddleware):

    def __init__(self, app):
        super().__init__(app)
        # connect to redis (lazy: no network call until first command)
        self.redis_client = redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=2,
            socket_timeout=2,
        )

    async def dispatch(self, request: Request, call_next):

        # only rate limit real POSTs to /chat; CORS preflight (OPTIONS) must not
        # consume the user's quota
        if request.url.path != "/chat" or request.method != "POST":
            return await call_next(request)

        # read thread_id from header (avoids consuming the request body)
        thread_id = request.headers.get("x-thread-id", None)

        # fallback to IP if header not found
        if thread_id:
            key = f"ratelimit:thread:{thread_id}"
        else:
            client_ip = request.client.host if request.client else "unknown"
            key = f"ratelimit:ip:{client_ip}"

        try:
            # atomically increment and set expiry on first hit
            count = self.redis_client.incr(key)
            if count == 1:
                self.redis_client.expire(key, TIME_WINDOW)

            if count > MAX_REQUESTS:
                seconds_left = self.redis_client.ttl(key)
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": "Too many requests! Please slow down.",
                        "retry_after_seconds": seconds_left,
                    },
                    headers={"Retry-After": str(max(seconds_left, 1))},
                )
        except redis.RedisError as e:
            # Fail open: a Redis outage should not take the whole chat API down.
            logger.warning(f"Rate limiter unavailable, allowing request: {e}")

        # everything is fine, pass the request through
        return await call_next(request)
