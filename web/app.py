#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os
import sys
import json
import time
import requests
import subprocess
import threading
from flask import Flask, render_template, request, jsonify, Response
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'sqlmap-web-tool-secret-key'

SQLMAP_API_HOST = '127.0.0.1'
SQLMAP_API_PORT = 8775
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLMAP_DIR = '/workspace/sqlmap-master'

tasks = {}
api_process = None


def check_api_status():
    try:
        resp = requests.get(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/', timeout=5)
        return resp.status_code in [200, 404]
    except:
        return False


def start_sqlmap_api():
    global api_process
    if not check_api_status():
        print("正在启动SQLMap API服务...")
        api_cmd = [
            sys.executable,
            os.path.join(SQLMAP_DIR, 'sqlmapapi.py'),
            '-s',
            '-H',
            SQLMAP_API_HOST,
            '-p',
            str(SQLMAP_API_PORT)
        ]
        api_process = subprocess.Popen(
            api_cmd,
            cwd=SQLMAP_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        for _ in range(30):
            time.sleep(1)
            if check_api_status():
                print("SQLMap API已启动成功")
                return True
        print("SQLMap API启动超时")
        return False
    return True


def create_task(target_url, options=None):
    try:
        resp = requests.get(
            f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/task/new'
        )
        if resp.status_code == 200:
            data = resp.json()
            task_id = data.get('taskid')
            if task_id:
                tasks[task_id] = {
                    'url': target_url,
                    'options': options,
                    'status': 'created',
                    'created_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'progress': 0,
                    'results': []
                }
            return task_id
    except Exception as e:
        print(f"Error creating task: {e}")
    return None


def start_scan(task_id, target_url, options):
    try:
        scan_options = {
            'url': target_url,
            'level': options.get('level', 1),
            'risk': options.get('risk', 1),
            'verbosity': options.get('verbosity', 1),
        }
        
        if options.get('method'):
            scan_options['method'] = options['method']
        if options.get('data'):
            scan_options['data'] = options['data']
        if options.get('cookie'):
            scan_options['cookie'] = options['cookie']
        if options.get('user_agent'):
            scan_options['agent'] = options['user_agent']
        if options.get('proxy'):
            scan_options['proxy'] = options['proxy']
        if options.get('threads'):
            scan_options['threads'] = int(options['threads'])
            
        resp = requests.post(
            f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/start',
            json=scan_options
        )
        
        if task_id in tasks:
            tasks[task_id]['status'] = 'running'
        
        return resp.json() if resp.status_code == 200 else None
    except Exception as e:
        print(f"Error starting scan: {e}")
    return None


def get_scan_status(task_id):
    try:
        resp = requests.get(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/status')
        return resp.json() if resp.status_code == 200 else None
    except:
        return None


def get_scan_data(task_id):
    try:
        resp = requests.get(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/data')
        return resp.json() if resp.status_code == 200 else None
    except:
        return None


def get_scan_log(task_id):
    try:
        resp = requests.get(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/log')
        return resp.json() if resp.status_code == 200 else None
    except:
        return None


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/status')
def api_status():
    running = check_api_status()
    return jsonify({
        'status': 'online' if running else 'offline',
        'sqlmap_api': running
    })


@app.route('/api/tasks', methods=['GET'])
def list_tasks():
    task_list = []
    for task_id, info in tasks.items():
        status_info = get_scan_status(task_id)
        if status_info:
            info['status'] = status_info.get('status', info.get('status'))
            info['progress'] = status_info.get('progress', info.get('progress', 0))
        
        data_info = get_scan_data(task_id)
        if data_info and data_info.get('data'):
            info['results'] = data_info['data']
            
        task_list.append({
            'id': task_id,
            'url': info.get('url', ''),
            'status': info.get('status', 'unknown'),
            'progress': info.get('progress', 0),
            'created_at': info.get('created_at', ''),
            'results': info.get('results', [])
        })
    
    return jsonify({'tasks': task_list})


@app.route('/api/task', methods=['POST'])
def create_new_task():
    data = request.json
    target_url = data.get('url', '').strip()
    
    if not target_url:
        return jsonify({'error': 'URL不能为空'}), 400
    
    if not target_url.startswith(('http://', 'https://')):
        target_url = 'http://' + target_url
    
    task_id = create_task(target_url, data)
    
    if task_id:
        start_scan(task_id, target_url, data)
        return jsonify({'task_id': task_id, 'status': 'started'})
    
    return jsonify({'error': '创建任务失败'}), 500


@app.route('/api/task/<task_id>')
def get_task(task_id):
    status_info = get_scan_status(task_id)
    data_info = get_scan_data(task_id)
    log_info = get_scan_log(task_id)
    
    return jsonify({
        'task_id': task_id,
        'status': status_info.get('status') if status_info else 'unknown',
        'progress': status_info.get('progress', 0) if status_info else 0,
        'results': data_info.get('data', []) if data_info else [],
        'logs': log_info.get('log', []) if log_info else []
    })


@app.route('/api/task/<task_id>/delete', methods=['DELETE'])
def delete_task(task_id):
    try:
        requests.delete(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/abort')
    except:
        pass
    
    if task_id in tasks:
        del tasks[task_id]
    
    return jsonify({'status': 'deleted'})


@app.route('/api/task/<task_id>/stop', methods=['POST'])
def stop_task(task_id):
    try:
        requests.post(f'http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}/scan/{task_id}/stop')
        if task_id in tasks:
            tasks[task_id]['status'] = 'stopped'
        return jsonify({'status': 'stopped'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def main():
    print("正在启动SQLMap Web可视化工具...")
    print(f"SQLMap目录: {SQLMAP_DIR}")
    
    time.sleep(2)
    if start_sqlmap_api():
        print(f"SQLMap API已启动: http://{SQLMAP_API_HOST}:{SQLMAP_API_PORT}")
    else:
        print("警告: SQLMap API启动失败，请检查是否安装了必要的依赖")
    
    print("\nWeb服务启动: http://127.0.0.1:5000")
    app.run(host='0.0.0.0', port=5000, debug=True, use_reloader=False)


if __name__ == '__main__':
    main()
