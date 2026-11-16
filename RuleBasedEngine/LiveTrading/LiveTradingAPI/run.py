"""Fixed-port, single-worker paper service. No port fallback."""
import socket
import uvicorn


if __name__ == '__main__':
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(('127.0.0.1', 3008))
        listener.listen(2048)
        uvicorn.Server(uvicorn.Config('app.main:app', host='127.0.0.1', port=3008,
                                     ws='websockets-sansio', log_level='warning')).run(sockets=[listener])
