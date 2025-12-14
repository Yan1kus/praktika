DROP DATABASE IF EXISTS doc_mgmt;
CREATE DATABASE doc_mgmt CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE doc_mgmt;

-- Пользователи
CREATE TABLE users (
    id INT PRIMARY KEY AUTO_INCREMENT,
    login VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARBINARY(255) NOT NULL,
    salt VARBINARY(50) NOT NULL,
    role ENUM('Администратор','Пользователь') NOT NULL,
    failed_attempts INT DEFAULT 0,
    locked BOOLEAN DEFAULT 0
);

-- Типы заявок
CREATE TABLE request_types (
    id INT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(50) UNIQUE NOT NULL
);

-- Заявки
CREATE TABLE requests (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT NOT NULL,
    type_id INT NOT NULL,
    description TEXT NOT NULL,
    status ENUM('На рассмотрении','В процессе','Выполнено') DEFAULT 'На рассмотрении',
    answer TEXT,
    created_at DATETIME,
    updated_at DATETIME,
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (type_id) REFERENCES request_types(id)
);

-- Логи
CREATE TABLE logs (
    id INT PRIMARY KEY AUTO_INCREMENT,
    user_id INT,
    action TEXT,
    timestamp DATETIME,
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- Комментарии
CREATE TABLE comments (
    id INT PRIMARY KEY AUTO_INCREMENT,
    request_id INT,
    user_id INT,
    comment TEXT,
    created_at DATETIME,
    FOREIGN KEY (request_id) REFERENCES requests(id),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

INSERT INTO request_types (name) VALUES
('Подключение интернета'),
('Поломка'),
('Технический вопрос'),
('Другое');
