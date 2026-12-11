from unittest.mock import Mock

import pytest

from run import check_interface


def response(content, version="1"):
    return Mock(status=200, read=lambda: content.encode(), getheader=lambda name: version)


def test_interface_checks_nested_imports():
    server = Mock()
    server.getresponse.side_effect = [
        response('{"release_version":"1"}'),
        response('<script type="module" src="/static/app.js?v=1"></script>'),
        response('import { init } from "./core/init.js";'),
        response('import { init } from "./init.js";'),
    ]
    check_interface(server, "1")
    server.request.assert_called_with("GET", "/static/core/init.js")
    assert server.request.call_count == 4


def test_interface_rejects_mixed_versions():
    server = Mock()
    server.getresponse.side_effect = [
        response('{"release_version":"1"}'),
        response('<script type="module" src="/static/app.js"></script>'),
        response("init()", version="2"),
    ]
    with pytest.raises(RuntimeError, match="Unexpected build"):
        check_interface(server, "1")
