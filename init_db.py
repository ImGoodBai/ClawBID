#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
初始化数据库脚本
"""

import os
import sqlite3

# 获取数据库路径
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database.db')

# 获取schema文件路径
SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'schema.sql')

def init_db():
    """初始化数据库"""
    # 连接数据库
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    
    # 读取schema文件
    with open(SCHEMA_PATH, 'r') as f:
        schema = f.read()
    
    # 执行SQL语句
    conn.executescript(schema)
    
    # 提交并关闭连接
    conn.commit()
    conn.close()
    
    print("数据库初始化完成")

if __name__ == "__main__":
    init_db()
