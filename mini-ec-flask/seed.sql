INSERT INTO products (name, price, stock, description, image_path, is_sensitive, likes_count) VALUES
    ('夜行バスの窓辺（A4ポスター）', 1800, 10, '雨上がりの高速道路とネオンを描いたイラストの頒布版。', NULL, 0, 12),
    ('65%配列キーキャップセット', 5400, 6, 'モノトーン基調のPBTキーキャップ。打鍵感重視。', NULL, 0, 8),
    ('限定ラフ集（R-15相当）', 1200, 15, '閲覧注意トグルの動作確認用サンプル作品。', NULL, 1, 5);

INSERT OR IGNORE INTO tags (name) VALUES ('イラスト'), ('ガジェット'), ('限定'), ('閲覧注意');

INSERT OR IGNORE INTO work_tags (product_id, tag_id)
SELECT p.id, t.id FROM products p JOIN tags t ON p.name LIKE '%ポスター%' AND t.name IN ('イラスト', '限定');
INSERT OR IGNORE INTO work_tags (product_id, tag_id)
SELECT p.id, t.id FROM products p JOIN tags t ON p.name LIKE '%キーキャップ%' AND t.name = 'ガジェット';
INSERT OR IGNORE INTO work_tags (product_id, tag_id)
SELECT p.id, t.id FROM products p JOIN tags t ON p.name LIKE '%ラフ集%' AND t.name IN ('イラスト', '閲覧注意');