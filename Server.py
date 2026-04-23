import socket
import threading
import re
from urllib.parse import parse_qs

# Жёстко прописанные данные для авторизации
VALID_LOGIN = "admin"
VALID_PASSWORD = "12345"

# HTML-страница с формой авторизации
LOGIN_FORM = """<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Авторизация</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 40px; }
        form { max-width: 300px; margin: 0 auto; }
        label { display: block; margin: 10px 0 5px; }
        input { width: 100%; padding: 8px; box-sizing: border-box; }
        button { margin-top: 15px; padding: 10px 20px; background: #4CAF50; color: white; border: none; cursor: pointer; }
        button:hover { background: #45a049; }
    </style>
</head>
<body>
    <h2 style="text-align: center;">Вход в систему</h2>
    <form method="POST" action="/login">
        <label for="login">Логин:</label>
        <input type="text" id="login" name="login" required>
        
        <label for="password">Пароль:</label>
        <input type="password" id="password" name="password" required>
        
        <button type="submit">Войти</button>
    </form>
</body>
</html>"""


def parse_request(request_data):
    """
    Парсит входящий HTTP-запрос.
    Возвращает кортеж: (метод, путь, заголовки, тело)
    """
    try:
        # Разделяем заголовки и тело запроса
        parts = request_data.split(b'\r\n\r\n', 1)
        header_part = parts[0].decode('utf-8', errors='ignore')
        body = parts[1] if len(parts) > 1 else b''
        
        lines = header_part.split('\r\n')
        
        # Первая строка: метод, путь, версия протокола
        request_line = lines[0].split()
        if len(request_line) < 2:
            return None, None, None, None
            
        method = request_line[0]
        path = request_line[1]
        
        # Парсим заголовки
        headers = {}
        for line in lines[1:]:
            if ':' in line:
                key, value = line.split(':', 1)
                headers[key.strip()] = value.strip()
        
        return method, path, headers, body
    except Exception as e:
        print(f"Ошибка парсинга запроса: {e}")
        return None, None, None, None


def parse_post_data(body):
    """
    Парсит данные POST-запроса в формате application/x-www-form-urlencoded.
    Возвращает словарь {параметр: значение}.
    """
    try:
        data_str = body.decode('utf-8', errors='ignore')
        return parse_qs(data_str)
    except:
        return {}


def create_response(status_code, status_text, content, content_type="text/html; charset=utf-8"):
    """
    Формирует корректный HTTP-ответ.
    """
    content_bytes = content.encode('utf-8') if isinstance(content, str) else content
    
    response = (
        f"HTTP/1.1 {status_code} {status_text}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(content_bytes)}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    ).encode('utf-8')
    
    return response + content_bytes


def handle_client(client_socket, client_address):
    """
    Обрабатывает подключение одного клиента в отдельном потоке.
    """
    print(f"[+] Подключён клиент: {client_address}")
    
    try:
        # Читаем данные из сокета (буфер 4096 байт)
        request_data = b""
        while True:
            chunk = client_socket.recv(4096)
            if not chunk:
                break
            request_data += chunk
            # Если заголовки прочитаны и есть Content-Length, проверяем, всё ли тело получено
            if b'\r\n\r\n' in request_data:
                headers_part = request_data.split(b'\r\n\r\n')[0].decode('utf-8', errors='ignore')
                if 'Content-Length:' in headers_part:
                    match = re.search(r'Content-Length:\s*(\d+)', headers_part)
                    if match:
                        content_length = int(match.group(1))
                        body_start = request_data.find(b'\r\n\r\n') + 4
                        if len(request_data) - body_start >= content_length:
                            break
                else:
                    # Если нет тела запроса (например, GET), завершаем чтение
                    break
        
        if not request_data:
            return
        
        # Парсим запрос
        method, path, headers, body = parse_request(request_data)
        
        if method is None:
            response = create_response(400, "Bad Request", "<h1>400 Bad Request</h1>")
            client_socket.sendall(response)
            return
        
        # Маршрутизация
        if method == "GET" and path == "/":
            # Отдаём форму авторизации
            response = create_response(200, "OK", LOGIN_FORM)
            client_socket.sendall(response)
            
        elif method == "POST" and path == "/login":
            # Обрабатываем авторизацию
            post_data = parse_post_data(body)
            login = post_data.get('login', [''])[0]
            password = post_data.get('password', [''])[0]
            
            if login == VALID_LOGIN and password == VALID_PASSWORD:
                # Успешная авторизация
                success_page = "<html><body><h1>Доступ разрешен</h1><p>Добро пожаловать, администратор!</p></body></html>"
                response = create_response(200, "OK", success_page)
            else:
                # Ошибка авторизации
                error_page = "<html><body><h1>Заблокировано</h1><p>Неверный логин или пароль. <a href='/'>Попробовать снова</a></p></body></html>"
                response = create_response(403, "Forbidden", error_page)
            
            client_socket.sendall(response)
            
        else:
            # Страница не найдена
            not_found = "<html><body><h1>404 Not Found</h1><p>Запрошенная страница не найдена. <a href='/'>На главную</a></p></body></html>"
            response = create_response(404, "Not Found", not_found)
            client_socket.sendall(response)
            
    except Exception as e:
        print(f"[-] Ошибка при обработке запроса от {client_address}: {e}")
        try:
            response = create_response(500, "Internal Server Error", "<h1>500 Internal Server Error</h1>")
            client_socket.sendall(response)
        except:
            pass
    finally:
        # Закрываем соединение с клиентом
        client_socket.close()
        print(f"[-] Клиент отключён: {client_address}")


def start_server(host='0.0.0.0', port=8080):
    """
    Запускает многопоточный HTTP-сервер.
    """
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    try:
        server_socket.bind((host, port))
        server_socket.listen(10)  # Очередь из 10 подключений
        print(f"✅ Сервер запущен: http://{host if host != '0.0.0.0' else 'localhost'}:{port}")
        print("📋 Доступные маршруты:")
        print("   GET  /      - форма авторизации")
        print("   POST /login - обработка авторизации")
        print("\nНажмите Ctrl+C для остановки сервера")
        
        while True:
            # Принимаем новое подключение
            client_socket, client_address = server_socket.accept()
            
            # Создаём отдельный поток для обработки клиента
            client_thread = threading.Thread(
                target=handle_client,
                args=(client_socket, client_address),
                daemon=True  # Поток завершится при остановке основного
            )
            client_thread.start()
            print(f"[🔄] Активных подключений: {threading.active_count() - 1}")
            
    except KeyboardInterrupt:
        print("\n🛑 Получен сигнал остановки. Завершаем работу...")
    except Exception as e:
        print(f"❌ Ошибка сервера: {e}")
    finally:
        server_socket.close()
        print("✅ Сервер остановлен")


if __name__ == "__main__":
    # Запуск сервера на порту 8080
    start_server(port=8080)