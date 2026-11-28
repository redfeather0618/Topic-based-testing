"""個人複核憑證：明確配置才開啟寫入，不從Sheet姓名推定授權。"""
import hashlib
import hmac
import json
import os
from foi_api.models import ApiError

class ReviewAuth:
    def __init__(self,read_token):
        self.read_token=read_token
        self.principals=[]
        try:
            values=json.loads(os.environ.get('FOI_REVIEW_PRINCIPALS','[]'))
            if not isinstance(values,list):raise ValueError()
            seen=set();tokens={read_token}
            for v in values:
                if set(v)!={'reviewer_id','token','role'} or v['role'] not in ('reviewer','review_admin'):raise ValueError()
                actor=v['reviewer_id'];token=v['token']
                if not isinstance(actor,str) or not actor.strip() or len(actor)>80 or any(ord(c)<32 for c in actor):raise ValueError()
                if not isinstance(token,str) or len(token)<16 or any(c.isspace() for c in token) or token in tokens or actor in seen:raise ValueError()
                self.principals.append((hashlib.sha256(token.encode()).digest(),{'reviewer_id':actor,'role':v['role']}));seen.add(actor);tokens.add(token)
        except (ValueError,TypeError,KeyError):
            raise ValueError('FOI_REVIEW_PRINCIPALS格式錯誤或身分／權杖重複；不回顯設定內容') from None

    def identify(self,credentials,*,write=False):
        if credentials is None:raise ApiError(401,'unauthorized','缺少或無效的存取權杖')
        token=credentials.credentials
        for digest,principal in self.principals:
            if hmac.compare_digest(hashlib.sha256(token.encode()).digest(),digest):return principal
        if hmac.compare_digest(token.encode(),self.read_token.encode()):
            if write:raise ApiError(403,'review_write_forbidden','共用讀取權杖不能進行人工複核')
            return None
        raise ApiError(401,'unauthorized','缺少或無效的存取權杖')
