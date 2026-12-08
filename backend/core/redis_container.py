class RedisContainer:
    def __init__(self):
        self.refresh = None  # db0
        self.ip = None       # db1
        self.token_black = None    # db4
        
redis_container = RedisContainer()