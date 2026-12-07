import json
import sqlite3
from dataclasses import asdict
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class ApiError(Exception):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.code = code
        self.details = details

    def document(self):
        return {'error': self.code, **self.details}


class HttpReply(Exception):
    """A dispatch result that must be sent with a non-200 status and a raw body."""

    def __init__(self, status, document):
        super().__init__(str(document))
        self.status = status
        self.document = document


class StationReplyUnknown(Exception):
    pass


def text_field(body, name):
    value = body.get(name) if isinstance(body, dict) else None
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, 'invalid_field', field=name)
    return value


def array_field(body, name):
    value = body.get(name) if isinstance(body, dict) else None
    if not isinstance(value, list) or not value:
        raise ApiError(400, 'invalid_field', field=name)
    return value


def post_json(base, path, body, timeout=5):
    url = base.rstrip('/') + path
    request = Request(url, data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                      headers={'Content-Type': 'application/json'}, method='POST')
    try:
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as error:
            with error:
                if not 400 <= error.code < 500:
                    raise StationReplyUnknown(url) from error
                document = json.load(error)
            if not isinstance(document, dict) or not isinstance(document.get('error'), str):
                raise StationReplyUnknown(url) from error
            code = document.pop('error')
            raise ApiError(error.code, code, **document) from error
    except (URLError, OSError, HTTPException, ValueError) as error:
        raise StationReplyUnknown(url) from error


class StationGateway:
    def __init__(self, stations, timeout=5):
        self.stations = dict(stations)
        self.timeout = timeout

    def _post(self, station, path, body):
        if station not in self.stations:
            raise ApiError(422, 'unconfigured_station', station=station)
        return post_json(self.stations[station], path, body, self.timeout)

    def load(self, station, order):
        return self._post(station, '/load', asdict(order))

    def list_executable_items(self, station, visit, order=None):
        return self._post(station, '/executables', {'visit': visit, 'order': order})

    def read_receipts(self, station, visit):
        return self._post(station, '/receipts', {'visit': visit})

    def release_item(self, identity):
        return self._post(identity.source, '/release_item', asdict(identity))

    def read_release_result(self, identity):
        return self._post(identity.source, '/read_release_result', asdict(identity))

    def register_handoff_order(self, identity):
        return self._post(identity.destination, '/register_handoff_order', asdict(identity))

    def read_handoff_order(self, identity):
        return self._post(identity.destination, '/read_handoff_order', asdict(identity))

    def register_merge(self, station, document):
        return self._post(station, '/register_merge', document)


def create_json_handler(routes, dispatch, after_operation=None):
    class JsonHandler(BaseHTTPRequestHandler):
        def log_request(self, code='-', size='-'):
            if isinstance(code, int) and code >= 500:
                super().log_request(code, size)

        def _reply(self, status, document):
            content = json.dumps(document, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def _body(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if length <= 0:
                    raise ValueError('missing body')
                body = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeError) as error:
                raise ApiError(400, 'invalid_json') from error
            if not isinstance(body, dict):
                raise ApiError(400, 'expected_object')
            return body

        def do_POST(self):
            try:
                if self.path not in routes:
                    raise ApiError(404, 'route_not_found')
                body = self._body()
                result = dispatch(self.path, body)
            except ApiError as error:
                self._reply(error.status, error.document())
                return
            except HttpReply as reply:
                self._reply(reply.status, reply.document)
                return
            except StationReplyUnknown:
                self._reply(503, {'error': 'station_reply_unknown'})
                return
            except sqlite3.Error as error:
                self.log_error('SQLite operation failed: %s', error)
                self._reply(503, {'error': 'storage_unavailable'})
                return
            if after_operation is not None and after_operation(self.path, body, result):
                self.close_connection = True
                return
            self._reply(200, result)

    return JsonHandler
