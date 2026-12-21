-- =============================================================================
-- 开发/测试环境内部账号种子数据(仅限非生产环境手工执行，可重复执行)
--
-- 用法:
--   docker exec -i dz-learn-pgvector psql -U dzlearn -d yu_ai_learn \
--     < backend/sql/seed_dev_accounts.sql
--
-- 默认账号(仅用于本地开发/mock 登录):
--   - 小程序学员: student / student123
--   - Web 后台管理员: admin / admin123
-- 密码以 bcrypt 哈希存储；生产环境请勿执行本脚本，或改用强密码重新生成哈希。
-- =============================================================================

INSERT INTO users (openid, username, password_hash, nickname, is_active)
VALUES (
    'mock_student_001',
    'student',
    '$2b$12$4tm.Stw9qmaNk.RJZR/sk.3k6y5uFsAlVA7YID8hpGJxnQjF1/gfW',
    '测试学员',
    TRUE
)
ON CONFLICT (username) DO NOTHING;

INSERT INTO admin_users (username, password_hash, is_active)
VALUES (
    'admin',
    '$2b$12$WrfORD3dCBQ2m2fSk7untO1Z4Pbq23O76Us3Q4y6hzGEHnETtzM3q',
    TRUE
)
ON CONFLICT (username) DO NOTHING;
