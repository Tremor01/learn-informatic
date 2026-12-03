class ApiError(Exception):
    def __init__(self, status, code, message, details=None, headers=None):
        super().__init__(code)
        self.status = status
        self.body = {'error': {'code': code, 'message': message}}
        if details is not None:
            self.body['error']['details'] = details
        self.headers = headers


def invalid_fields(exc):
    return [dict(path=list(e['loc'][:-1] if e['type'] == 'extra_forbidden' else e['loc']), code=e['type'])
            for e in exc.errors()]


def missing():
    return ApiError(404, 'NOT_FOUND', 'Запись не найдена')
