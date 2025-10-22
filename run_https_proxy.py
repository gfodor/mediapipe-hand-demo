#!/usr/bin/env python3
"""
Launch the MediaPipe web hand demo with a local HTTP backend that is exposed
through an HTTPS terminator. TLS is terminated locally so that browsers that
require a secure context (for camera access, etc.) can load the demo via HTTPS.
"""

import argparse
import asyncio
import functools
import os
import ssl
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional, Tuple


def start_http_backend(
    directory: str,
    host: str,
    port: int,
) -> Tuple[ThreadingHTTPServer, threading.Thread]:
    """Start a simple threaded HTTP server that serves static files."""
    handler = functools.partial(SimpleHTTPRequestHandler, directory=directory)
    httpd = ThreadingHTTPServer((host, port), handler)

    def serve() -> None:
        try:
            httpd.serve_forever()
        finally:
            httpd.server_close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return httpd, thread


async def proxy_connection(
    client_reader: asyncio.StreamReader,
    client_writer: asyncio.StreamWriter,
    backend_host: str,
    backend_port: int,
) -> None:
    """Proxy a single TLS-terminated connection to the plain HTTP backend."""
    try:
        backend_reader, backend_writer = await asyncio.open_connection(
            backend_host, backend_port
        )
    except Exception as exc:
        print(f"[proxy] failed to connect to backend: {exc}", file=sys.stderr)
        client_writer.close()
        await client_writer.wait_closed()
        return

    async def pipe(
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
        except Exception:
            # Connection drops are expected when clients leave early.
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    await asyncio.gather(
        pipe(client_reader, backend_writer),
        pipe(backend_reader, client_writer),
        return_exceptions=True,
    )


async def run_https_terminator(
    host: str,
    port: int,
    backend_host: str,
    backend_port: int,
    cert_path: str,
    key_path: Optional[str],
) -> None:
    """Start an asyncio-based TLS termination proxy."""
    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.load_cert_chain(certfile=cert_path, keyfile=key_path)

    server = await asyncio.start_server(
        lambda r, w: proxy_connection(r, w, backend_host, backend_port),
        host,
        port,
        ssl=ssl_ctx,
    )

    sockets = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
    print(
        f"[proxy] Listening on https://{host}:{port} "
        f"(TLS terminated here, proxying to http://{backend_host}:{backend_port})"
    )
    async with server:
        await server.serve_forever()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Serve the MediaPipe web demo via HTTPS by running a local HTTP "
            "backend and TLS terminator proxy."
        )
    )
    parser.add_argument(
        "--directory",
        default=os.getcwd(),
        help="Directory to serve (defaults to the current working directory).",
    )
    parser.add_argument(
        "--backend-host",
        default="127.0.0.1",
        help="Host for the local HTTP backend (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--backend-port",
        type=int,
        default=8000,
        help="Port for the local HTTP backend (default: 8000).",
    )
    parser.add_argument(
        "--frontend-host",
        default="127.0.0.1",
        help="Host for the HTTPS terminator (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--frontend-port",
        type=int,
        default=8443,
        help="Port for the HTTPS terminator (default: 8443).",
    )
    parser.add_argument(
        "--cert",
        required=True,
        help="Path to the PEM encoded certificate file.",
    )
    parser.add_argument(
        "--key",
        help=(
            "Path to the PEM encoded private key file. "
            "If omitted, the certificate file is assumed to include the key."
        ),
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    directory = os.path.abspath(args.directory)
    if not os.path.isdir(directory):
        print(f"Directory does not exist: {directory}", file=sys.stderr)
        sys.exit(1)

    httpd, backend_thread = start_http_backend(
        directory=directory,
        host=args.backend_host,
        port=args.backend_port,
    )
    print(
        f"[backend] Serving {directory} at "
        f"http://{args.backend_host}:{args.backend_port}"
    )

    try:
        asyncio.run(
            run_https_terminator(
                host=args.frontend_host,
                port=args.frontend_port,
                backend_host=args.backend_host,
                backend_port=args.backend_port,
                cert_path=args.cert,
                key_path=args.key,
            )
        )
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        backend_thread.join()
        print("[proxy] Clean shutdown complete.")


if __name__ == "__main__":
    main()
