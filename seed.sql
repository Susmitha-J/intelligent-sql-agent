CREATE TABLE customers (
  id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  country TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE orders (
  id SERIAL PRIMARY KEY,
  customer_id INT NOT NULL REFERENCES customers(id),
  total NUMERIC(10,2) NOT NULL,
  created_at TIMESTAMP DEFAULT NOW()
);

INSERT INTO customers (name, country) VALUES
('Asha', 'India'),
('Ben', 'USA'),
('Carla', 'Canada'),
('Deepak', 'India'),
('Ethan', 'USA');

INSERT INTO orders (customer_id, total) VALUES
(1, 120.50),
(1, 75.00),
(2, 300.00),
(3, 40.25),
(4, 500.00),
(5, 60.00),
(4, 20.00);
