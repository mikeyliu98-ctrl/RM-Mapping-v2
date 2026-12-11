"""Readable audit inputs with exact, hash-bound references to stored image data."""
import base64
from copy import deepcopy

from policy_mapping_v2.workflow.storage import digest


def compact_audit_payload(payload, request_file, input_sha256, *, pointer=''):
    """Reference only binary image/PDF fields; never shorten text or actual inputs."""
    def reference(encoded, media_type, path):
        pixels = base64.b64decode(encoded, validate=True)
        kind = 'image' if media_type.startswith('image/') else 'content'
        return {'storage': 'full_request_file', 'request_file': request_file,
            'request_sha256': input_sha256, 'json_pointer': path, 'media_type': media_type,
            f'{kind}_sha256': digest(pixels), f'{kind}_bytes': len(pixels)}

    def visit(node, path):
        if isinstance(node, list):
            return [visit(child, f'{path}/{index}') for index, child in enumerate(node)]
        if not isinstance(node, dict):
            return deepcopy(node)
        result = {}
        for key, child in node.items():
            location = f"{path}/{key.replace('~', '~0').replace('/', '~1')}"
            try:
                if key in {'image_url', 'file_data'} and isinstance(child, str) and child.startswith('data:'):
                    header, encoded = child.split(',', 1)
                    result[key] = reference(encoded, header[5:].split(';', 1)[0], location)
                    continue
                if key == 'data' and node.get('type') == 'base64' and node.get('media_type', '').startswith(('image/', 'application/pdf')):
                    result[key] = reference(child, node['media_type'], location)
                    continue
            except (ValueError, TypeError):
                # Diagnostics must not mask the original transport failure.
                pass
            result[key] = visit(child, location)
        return result
    return visit(payload, pointer)


def compact_audit_input(input_items, request_file, input_sha256):
    """Policy requests store their unchanged messages at /logical/input."""
    return compact_audit_payload(input_items, request_file, input_sha256, pointer='/logical/input')
