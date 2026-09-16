import os
import pymysql
from dotenv import load_dotenv

# Load biến môi trường từ .env
load_dotenv()

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", 3306))
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "safe_worker_db")

def init_database():
    sql_file_path = os.path.join(os.path.dirname(__file__), "init.sql")
    if not os.path.exists(sql_file_path):
        print(f"❌ Không tìm thấy file: {sql_file_path}")
        return

    print(f"Connecting to MySQL at {DB_HOST}:{DB_PORT} with user '{DB_USER}'...")
    try:
        connection = pymysql.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            autocommit=True
        )
    except Exception as e:
        print(f"❌ Lỗi kết nối MySQL: {e}")
        print("👉 Hãy kiểm tra lại MySQL đã bật chưa (XAMPP / Laragon / MySQL Service) và cấu hình trong file .env.")
        return

    try:
        with open(sql_file_path, "r", encoding="utf-8") as f:
            sql_script = f.read()

        # Tách các câu lệnh theo dấu chấm phẩy
        statements = sql_script.split(";")
        with connection.cursor() as cursor:
            for statement in statements:
                stmt = statement.strip()
                if stmt:
                    cursor.execute(stmt)

        print(f"✅ Khởi tạo Database '{DB_NAME}' và toàn bộ các bảng thành công!")
    except Exception as e:
        print(f"❌ Lỗi thực thi SQL: {e}")
    finally:
        connection.close()

if __name__ == "__main__":
    init_database()
