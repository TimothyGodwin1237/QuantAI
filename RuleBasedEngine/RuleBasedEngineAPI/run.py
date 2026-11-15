"""Start the local Rule-Based Engine API on its fixed port."""
import argparse
import socket

import uvicorn


def main():
    parser = argparse.ArgumentParser(description='Rule-Based Engine API: 127.0.0.1:3006 (fixed port)')
    parser.parse_args()
    # Reserve the port before app startup can recover jobs or touch the DB.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(('127.0.0.1', 3006))
        except OSError as exc:
            parser.exit(1, f'API port 3006 is unavailable: {exc.strerror}\n')
        listener.listen(2048)
        config = uvicorn.Config('app.main:app', host='127.0.0.1', port=3006, ws='websockets-sansio')
        uvicorn.Server(config).run(sockets=[listener])


if __name__ == '__main__':
    main()
