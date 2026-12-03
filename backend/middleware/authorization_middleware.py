from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import Request
from fastapi.responses import JSONResponse
from db.postgres.client_config import AsyncSessionLocal

from model.base import TokenBlock
from sqlalchemy import func, select, and_, delete

import jwt, json
from utils.token_utils import decodeAccessToken


class AuthorizationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        
        force_logout = False
        
        """/todos/condition_list로 호출할 경우, /todos/create로 Redirect(편법으로 /todos/create를 호출하는 Router보다 위에 작성하면 되긴 하지만)
            따라서, /conditions를 따로 추가(2026-06-30)
        """
        # if not request.url.path.startswith("/todos"):
        #     return await call_next(request)
        
        if not (request.url.path.startswith("/todos") or request.url.path.startswith("/conditions")):
            return await call_next(request)
        
        user_id = request.headers.get("userId")
        
        if not user_id :
            return JSONResponse(status_code=400,content={"code" : "empty_id", "message" : "회원ID가 비어있습니다."})
        
        access_token = request.cookies.get("access_token")
        
        if not access_token :
            return JSONResponse(status_code=401,content={"code" : "empty_token", "message" : "토큰이 비어있습니다."})
        
        try :
            # 1. Token 검증(만료, 유효성, 기타 에러만 검증)
            json_data = json.loads(decodeAccessToken(access_token, 'jwt'))

            token_type = json_data["type"]
            
            if token_type != "access":
                return JSONResponse(status_code=403,content={"code" : "wrong_token_type", "message" : f"'{token_type}' 토큰은 이 API에서 사용할 수 없습니다."})
            
            
            token_user_id = json_data["user_id"]
    
            # 2. Token의 userId와 Header의 userId 비교 : 일치할 경우, 정상. 일치하지 않을 경우 블랙리스트 처리
            if user_id != token_user_id:
                return JSONResponse(status_code=403,content={"code" : "user_mismatch", "message" : "요청한 회원ID와 토큰의 사용자ID가 일치하지 않습니다.", "force_logout": True})


            is_token_blacklisted = False
            
            # 3. Access Token이 블랙리스트에 등록되어 있을 경우, 처리(401) - Redis에서 조회
            # DB에도 등록은 하지만, 데이터가 계속 늘어나는 만큼 Redis에서 조회하는 것이 더 효율적일 것으로 판단. DB는 기록용으로만 사용
            async with AsyncSessionLocal() as session:
                token_stmt = select(TokenBlock).where(TokenBlock.accessJti == json_data["jti"])
                result = await session.execute(token_stmt)
                
                # scalar_one_or_none의 경우, 2개 이상일 경우 에러 발생. 따라서, scalar()로 변경
                block_token = result.scalar()
                
                if block_token:
                    is_token_blacklisted = True
            
            
            if is_token_blacklisted:
                return JSONResponse(status_code=401,content={"code" : "token_blacklist", "message" : "해당 토큰은 사용 중지된 토큰입니다.", "force_logout": True})
            
            request.state.user = json_data["user_id"]
            
        except jwt.ExpiredSignatureError as e:
            return JSONResponse(
                status_code=401,
                content={"code": "expired", "message": "토큰이 만료되었습니다.", "force_logout" : False}
            )
        except jwt.InvalidTokenError as e:
            return JSONResponse(
                status_code=401,
                content={"code": "invalid", "message": "유효하지 않은 토큰입니다.", "force_logout" : True}
            )
        except Exception as e:
            print(f"AuthorizationMiddleware Error: {str(e)}")
            return JSONResponse(
                status_code=500,
                content={"code": "fail", "message": str(e) or "Service Error", "force_logout" : True}
            )
            
        
        response = await call_next(request)
        return response