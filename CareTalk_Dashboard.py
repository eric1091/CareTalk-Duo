# -*- coding: utf-8 -*-
"""CareTalk Duo / Complete Kit · Nurse Dashboard

- Python 3 + Tkinter. Demo mode works with standard Python only.
- Optional real Arduino UNO via USB: pip install pyserial.
- Compatible with CareTalk Duo v2 sketch, 115200 baud.
- Never use this demonstration as a real clinical emergency call system.
"""
import csv
import math
import random
import statistics
import sys
import threading
import time
import tkinter as tk
from collections import deque
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

BG = '#090f1d'
SURFACE = '#111d30'
CARD = '#17263d'
LINE = '#2b3b55'
WHITE = '#f2f7ff'
MUTED = '#a2b4d0'
CYAN = '#53c5e7'
GREEN = '#34d399'
AMBER = '#ffbf61'
RED = '#ff5a68'
BLUE = '#7aa9ff'
RED_BG = '#601c2c'
BTN_BLUE = '#2467a6'
FONT = 'Malgun Gothic' if sys.platform.startswith('win') else 'DejaVu Sans'
CODES = {'WATER':'물 요청','POSITION':'자세 변경','PAIN':'통증 호소','SOS':'긴급 도움','HELP':'일반 도움','NONE':'선택 없음'}
STAGES = {'IDLE':'대기','WAIT':'확인 대기','ACK':'접수 확인','COMING':'이동 중','DONE':'처리 완료'}


def now_hms():
    return datetime.now().strftime('%H:%M:%S')


def plain_text_widget(parent, **kwargs):
    return tk.Label(parent, bg=kwargs.pop('bg', BG), fg=kwargs.pop('fg', WHITE), font=(FONT, kwargs.pop('size', 11), kwargs.pop('weight', 'normal')), **kwargs)


class CareTalkDashboard:
    def __init__(self, root):
        self.root = root
        root.title('CareTalk Duo | 재활 보조 호출 시스템 · 간호사 관제')
        root.geometry(f'{max(1000, min(1390, root.winfo_screenwidth() - 30))}x{max(700, min(900, root.winfo_screenheight() - 75))}')
        root.minsize(1000, 700)
        root.configure(bg=BG)
        self.mode = 'DEMO'
        self.port = None
        self.rx = b''
        self.arduino_ready = False
        self.last_data = 0.0
        self.pending_stage = None
        self.pending_at = 0.0
        self.serial_err = ''
        self.demo_id = 0
        self.request = None
        self.history = []
        self.selected = 'NONE'
        self.hold_pct = 0
        self.hold_name = 'NONE'
        self.center = (512, 512)
        self.x_raw, self.y_raw, self.x_ema, self.y_ema = 512, 512, 512, 512
        self.ema_fx, self.ema_fy = 512.0, 512.0
        self.series = deque(maxlen=95)
        self._history_signature = None
        self.axis = 'X'
        self.last_graph = 0.0
        self.first_at = 0.0
        self.last_alarm = 0.0
        self.last_alert_toggle = 0.0
        self.flash = False
        self.sound_enabled = tk.BooleanVar(value=True)
        self.status_msg = tk.StringVar(value='시뮬레이션 모드 · 실제 Arduino 미연결')
        self.port_var = tk.StringVar(value='COM3')
        self.mode_label = tk.StringVar(value='DEMO MODE')
        self.elapsed_var = tk.StringVar(value='—')
        self.count_var = tk.StringVar(value='0')
        self.avg_var = tk.StringVar(value='—')
        self.signal_label = tk.StringVar(value='ADC 데이터 대기 중')
        self.cal_label = tk.StringVar(value='중심 보정: X=512 / Y=512 (데모)')
        self.selection_label = tk.StringVar(value='선택 없음')
        self.hold_label = tk.StringVar(value='실물 조이스틱을 1.5초 유지하면 자동 전송')
        self.event_label = tk.StringVar(value='준비 완료. 가상 요청을 보내 동작을 시연해 보세요.')
        self._build()
        self._seed_demo()
        self._redraw()
        root.after(100, self._tick)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def _label(self, parent, text='', size=11, color=WHITE, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent.cget('bg'), fg=color,
                        font=(FONT, size, 'bold' if bold else 'normal'), **kw)

    def _button(self, parent, title, command, color=BTN_BLUE, width=None):
        return tk.Button(parent, text=title, command=command, bg=color, fg='white',
                         activebackground=BLUE, activeforeground='white', relief='flat',
                         cursor='hand2', font=(FONT, 10, 'bold'), padx=13, pady=9,
                         disabledforeground='#8190aa', width=width, borderwidth=0)

    def _panel(self, parent, **grid):
        f = tk.Frame(parent, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        f.grid(**grid)
        return f

    def _build(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill='x', padx=22, pady=(17, 10))
        heading = tk.Frame(header, bg=BG)
        heading.pack(side='left', fill='x', expand=True)
        self._label(heading, 'CareTalk', 26, WHITE, True).pack(side='left')
        self._label(heading, '  /  Rehab Assist · Adaptive Call', 12, CYAN, True).pack(side='left', pady=(15, 0))
        self.mode_tag = tk.Label(header, textvariable=self.mode_label, bg='#173d42', fg=GREEN,
                                 font=(FONT, 10, 'bold'), padx=13, pady=7)
        self.mode_tag.pack(side='right')

        bar = tk.Frame(self.root, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
        bar.pack(fill='x', padx=22, pady=(0, 10), ipady=8)
        self._label(bar, '연결 상태', 10, MUTED).pack(side='left', padx=(15, 7))
        self.conn_label = self._label(bar, '● 시뮬레이션', 10, GREEN, True)
        self.conn_label.pack(side='left')
        self._label(bar, '포트', 10, MUTED).pack(side='left', padx=(30, 6))
        self.port_entry = tk.Entry(bar, textvariable=self.port_var, width=8, bg=CARD,
                                   fg=WHITE, insertbackground=WHITE, relief='flat',
                                   font=(FONT, 10))
        self.port_entry.pack(side='left', ipady=5)
        self._button(bar, '포트 검색', self.scan_ports, '#293954').pack(side='left', padx=6)
        self.connect_btn = self._button(bar, 'Arduino 연결', self.connect)
        self.connect_btn.pack(side='left', padx=(0, 8))
        self._button(bar, '가상 모드', self.go_demo, '#344358').pack(side='left')
        self._button(bar, 'CSV 내보내기', self.export_csv, '#344358').pack(side='right', padx=(6, 13))
        self.mute_button = self._button(bar, '🔊 소리 켜짐', self.toggle_sound, '#344358')
        self.mute_button.pack(side='right')

        self.alert = tk.Frame(self.root, bg=RED_BG, highlightthickness=1, highlightbackground=RED)
        self.alert.pack(fill='x', padx=22, pady=(0, 10), ipady=8)
        self.alert_title = tk.Label(self.alert, text='긴급 호출 감지 시 이 영역에 큰 경보가 표시됩니다',
                                    font=(FONT, 17, 'bold'), bg=RED_BG, fg='#ffe8ec')
        self.alert_title.pack(side='left', padx=20)
        self.alert_sub = tk.Label(self.alert, text='일반 호출에는 조용한 알림 · 긴급 호출에는 반복 경보음',
                                  font=(FONT, 10), bg=RED_BG, fg='#fbc2ca')
        self.alert_sub.pack(side='right', padx=17)

        metrics = tk.Frame(self.root, bg=BG)
        metrics.pack(fill='x', padx=22, pady=(0, 10))
        for i in range(4): metrics.grid_columnconfigure(i, weight=1, uniform='metric')
        self.metric_refs = []
        for i, (label, value, color) in enumerate([
            ('요청 접수 건수', self.count_var, BLUE),
            ('간호사 평균 접수시간', self.avg_var, CYAN),
            ('미확인 경과', self.elapsed_var, AMBER),
            ('입력 보정 / 필터', tk.StringVar(value='활성화'), GREEN)]):
            f = tk.Frame(metrics, bg=SURFACE, highlightbackground=LINE, highlightthickness=1)
            f.grid(row=0, column=i, sticky='nsew', padx=(0, 8) if i<3 else 0)
            self._label(f, label, 10, MUTED).pack(anchor='w', padx=16, pady=(9, 0))
            tk.Label(f, textvariable=value, font=(FONT, 20, 'bold'), bg=SURFACE, fg=color).pack(anchor='w', padx=16, pady=(0, 10))
            self.metric_refs.append(f)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill='both', expand=True, padx=22, pady=(0, 8))
        body.grid_columnconfigure(0, weight=5, uniform='main')
        body.grid_columnconfigure(1, weight=4, uniform='main')
        body.grid_rowconfigure(0, weight=1)
        left = self._panel(body, row=0, column=0, sticky='nsew', padx=(0, 10))
        right = self._panel(body, row=0, column=1, sticky='nsew')
        self._build_left(left)
        self._build_right(right)

        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill='x', padx=22, pady=(0, 8))
        self._label(footer, '※ 교육용 프로토타입: 실제 의료진 호출 장치를 대체하지 않습니다. 그래프의 변동량은 임상적 손떨림·정확도 수치가 아닙니다.',
                    9, MUTED).pack(side='left')
        self._label(footer, 'Arduino UNO / 115200 baud / EMA 0.30', 9, MUTED).pack(side='right')

    def _build_left(self, parent):
        self._label(parent, '01  간호사 · 보호자 관제', 14, WHITE, True).pack(anchor='w', padx=18, pady=(16, 10))
        case = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        case.pack(fill='x', padx=18, pady=(0, 12), ipady=12)
        self.case_badge = tk.Label(case, text='대기', bg='#23435d', fg=BLUE,
                                   font=(FONT, 10, 'bold'), padx=10, pady=5)
        self.case_badge.pack(anchor='w', padx=17, pady=(13, 6))
        self.case_title = tk.Label(case, text='새로운 호출을 기다리고 있습니다', bg=CARD,
                                   fg=WHITE, font=(FONT, 21, 'bold'))
        self.case_title.pack(anchor='w', padx=17)
        self.case_info = tk.Label(case, text='환자 요청이 들어오면 이곳에 표시됩니다',
                                  bg=CARD, fg=MUTED, font=(FONT, 11))
        self.case_info.pack(anchor='w', padx=17, pady=(5, 0))
        action_bar = tk.Frame(parent, bg=SURFACE)
        action_bar.pack(fill='x', padx=18, pady=(0, 13))
        self.ack_btn = self._button(action_bar, '① 접수 확인', lambda: self.action('ACK'), BTN_BLUE)
        self.ack_btn.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.coming_btn = self._button(action_bar, '② 이동 중', lambda: self.action('COMING'), '#227e74')
        self.coming_btn.pack(side='left', fill='x', expand=True, padx=(0, 6))
        self.done_btn = self._button(action_bar, '③ 처리 완료', lambda: self.action('DONE'), '#375b70')
        self.done_btn.pack(side='left', fill='x', expand=True)

        patient = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        patient.pack(fill='x', padx=18, pady=(0, 12))
        self._label(patient, '환자 측 피드백  /  실제 장치에서는 LED 3개로 상태 표시', 10, CYAN, True).pack(anchor='w', padx=14, pady=(11, 7))
        self.patient_text = tk.Label(patient, text='요청 대기 중', bg=CARD, fg=WHITE,
                                     font=(FONT, 17, 'bold'))
        self.patient_text.pack(anchor='w', padx=14)
        line = tk.Frame(patient, bg=CARD)
        line.pack(fill='x', padx=14, pady=(10, 10))
        self.leds = {}
        for key, name, color in [('yellow','전송·대기',AMBER),('blue','접수',BLUE),('green','이동·완료',GREEN)]:
            sf = tk.Frame(line, bg=CARD)
            sf.pack(side='left', expand=True, fill='x')
            c = tk.Canvas(sf, width=26, height=26, bg=CARD, highlightthickness=0)
            c.pack(side='left')
            oval = c.create_oval(4,4,22,22,fill='#28354b',outline=color,width=2)
            self._label(sf, name, 10, MUTED).pack(side='left', padx=(4, 0))
            self.leds[key] = (c, oval, color)

        demo = tk.Frame(parent, bg='#1b2d43', highlightbackground='#385473', highlightthickness=1)
        demo.pack(fill='x', padx=18, pady=(0, 12))
        self._label(demo, '시연용 테스트 호출  ·  Arduino 없이 화면 검증', 11, WHITE, True).pack(anchor='w', padx=12, pady=(10, 8))
        demo_row = tk.Frame(demo, bg='#1b2d43')
        demo_row.pack(fill='x', padx=12, pady=(0, 11))
        for label, code, color in [
            ('물 요청','WATER','#305578'),('자세 변경','POSITION','#305578'),
            ('통증 호소','PAIN','#7a5b2c'),('🚨 긴급 호출','SOS','#a12e43')]:
            self._button(demo_row, label, lambda c=code: self.demo_request(c), color).pack(side='left', fill='x', expand=True, padx=(0, 6))

        self._label(parent, '요청 처리 기록', 11, WHITE, True).pack(anchor='w', padx=18, pady=(0, 6))
        table_frame = tk.Frame(parent, bg=CARD)
        table_frame.pack(fill='both', expand=True, padx=18, pady=(0, 12))
        self.hist = ttk.Treeview(table_frame, columns=('time','name','status','response'), show='headings', height=5)
        for col, title, width in [('time','시각',83),('name','요청',130),('status','상태',100),('response','접수(초)',80)]:
            self.hist.heading(col, text=title)
            self.hist.column(col,width=width,anchor='center',stretch=(col=='name'))
        scroll = ttk.Scrollbar(table_frame, orient='vertical', command=self.hist.yview)
        self.hist.configure(yscrollcommand=scroll.set)
        self.hist.pack(side='left',fill='both',expand=True)
        scroll.pack(side='right',fill='y')
        sty = ttk.Style()
        sty.theme_use('clam')
        sty.configure('Treeview', background=CARD, foreground=WHITE, fieldbackground=CARD,
                      rowheight=25, borderwidth=0, font=(FONT,10))
        sty.configure('Treeview.Heading', background='#233750', foreground=WHITE, font=(FONT,10,'bold'))
        sty.map('Treeview',background=[('selected','#345777')],foreground=[('selected','#ffffff')])

    def _build_right(self, parent):
        self._label(parent, '02  실시간 입력 신호 분석', 14, WHITE, True).pack(anchor='w', padx=16, pady=(11, 2))
        self._label(parent, 'Arduino가 전송하는 ADC 원본값 / EMA 필터값', 10, MUTED).pack(anchor='w', padx=16)
        tabs = tk.Frame(parent, bg=SURFACE)
        tabs.pack(fill='x', padx=16, pady=(6, 5))
        self.x_btn = self._button(tabs, 'X축 그래프', lambda: self.set_axis('X'), '#27587c')
        self.x_btn.pack(side='left', padx=(0,7))
        self.y_btn = self._button(tabs, 'Y축 그래프', lambda: self.set_axis('Y'), '#334155')
        self.y_btn.pack(side='left')
        self._label(tabs, '● 원본', 10, BLUE).pack(side='right', padx=(9, 0))
        self._label(tabs, '● 필터', 10, GREEN).pack(side='right')
        graph_wrap = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        graph_wrap.pack(fill='x', padx=16)
        self.graph = tk.Canvas(graph_wrap, height=152, bg=CARD, highlightthickness=0)
        self.graph.pack(fill='x', padx=5, pady=5)
        self.graph.bind('<Configure>', lambda e: self._draw_graph())

        stats = tk.Frame(parent, bg=SURFACE)
        stats.pack(fill='x', padx=16, pady=(7, 2))
        stats.grid_columnconfigure(0, weight=1)
        stats.grid_columnconfigure(1, weight=1)
        self.raw_stat = self._stat_box(stats, 0,0, '원본 ADC (X / Y)', '512 / 512', BLUE)
        self.filter_stat = self._stat_box(stats,0,1,'EMA 필터 (X / Y)','512 / 512',GREEN)
        self.raw_jitter_stat = self._stat_box(stats,1,0,'원본 평균 변화량','—',AMBER)
        self.filter_jitter_stat = self._stat_box(stats,1,1,'필터 평균 변화량','—',CYAN)

        self._label(parent, '조이스틱 판정 · 보정 현황', 11, WHITE, True).pack(anchor='w', padx=16, pady=(5, 5))
        cal_box = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        cal_box.pack(fill='x', padx=16, pady=(0, 9))
        tk.Label(cal_box, textvariable=self.cal_label, bg=CARD,fg=MUTED,font=(FONT,10)).pack(anchor='w',padx=12,pady=(9,3))
        tk.Label(cal_box, textvariable=self.selection_label, bg=CARD,fg=WHITE,font=(FONT,12,'bold')).pack(anchor='w',padx=12,pady=(0,7))
        self.hold_progress = ttk.Progressbar(cal_box, orient='horizontal', mode='determinate', maximum=100)
        self.hold_progress.pack(fill='x', padx=12,pady=(0,5))
        tk.Label(cal_box, textvariable=self.hold_label, bg=CARD,fg=MUTED,font=(FONT,10)).pack(anchor='w',padx=12,pady=(0,10))

        self._label(parent, '처리 상태 · 최근 시스템 이벤트', 11, WHITE, True).pack(anchor='w', padx=16, pady=(1, 5))
        evt = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        evt.pack(fill='both', expand=True, padx=16, pady=(0, 12))
        tk.Label(evt,textvariable=self.event_label, bg=CARD, fg=CYAN, justify='left', anchor='nw',
                 wraplength=380,font=(FONT,10)).pack(fill='both',expand=True,padx=12,pady=10)

    def _stat_box(self, parent, r,c,label,value,color):
        frame = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        frame.grid(row=r,column=c,sticky='nsew',padx=(0,7) if c==0 else 0,pady=(0,7))
        self._label(frame,label,9,MUTED).pack(anchor='w',padx=12,pady=(8,0))
        v=tk.Label(frame,text=value,fg=color,bg=CARD,font=(FONT,14,'bold'))
        v.pack(anchor='w',padx=12,pady=(0,8))
        return v

    def toggle_sound(self):
        val=not self.sound_enabled.get()
        self.sound_enabled.set(val)
        self.mute_button.config(text='🔊 소리 켜짐' if val else '🔇 음소거')
        self.event_label.set('경고음을 ' + ('활성화했습니다.' if val else '음소거했습니다. 화면 경고는 계속 표시됩니다.'))

    def set_axis(self, axis):
        self.axis=axis
        self.x_btn.config(bg='#27587c' if axis=='X' else '#334155')
        self.y_btn.config(bg='#27587c' if axis=='Y' else '#334155')
        self._draw_graph()

    def scan_ports(self):
        if list_ports is None:
            messagebox.showinfo('시리얼 설치', 'USB 연결에는 pyserial이 필요합니다.\n명령 프롬프트: py -m pip install pyserial')
            return
        ports = list(list_ports.comports())
        if not ports:
            messagebox.showinfo('포트 검색', '연결된 장치가 없습니다. USB 케이블과 Arduino 전원을 확인해 주세요.')
            return
        preferred = next((p.device for p in ports if any(k in p.description.lower() for k in ('arduino','ch340','usb-serial'))),ports[0].device)
        self.port_var.set(preferred)
        messagebox.showinfo('포트 검색', '\n'.join(f'{p.device}  {p.description}' for p in ports))

    def connect(self):
        if serial is None:
            messagebox.showerror('pyserial 필요','USB 연결을 위해 다음을 실행하세요.\npy -m pip install pyserial')
            return
        self._close_port()
        try:
            self.port=serial.Serial(self.port_var.get().strip(),115200,timeout=0,write_timeout=0.3)
        except Exception as exc:
            self.port=None
            messagebox.showerror('연결 실패', f'포트를 열 수 없습니다:\n{exc}\n\nCareTalk PC 또는 Arduino 시리얼 모니터에서 동일 COM 포트를 사용 중인지 확인해 주세요.')
            return
        self.mode='HARDWARE'
        self.mode_label.set('USB HARDWARE')
        self.mode_tag.config(bg='#203750',fg=BLUE)
        self.connect_btn.config(text='재연결')
        self.arduino_ready=False
        self.last_data=time.monotonic()
        self.rx=b''
        self.request=None
        self.pending_stage=None
        self.event_label.set('USB 연결 완료. Arduino 재시작 후 HELLO 명령으로 동기화합니다.\n처음 2초 동안 조이스틱을 중앙에 놓으세요.')
        self.hold_progress['value']=0
        self._redraw()
        self.root.after(2300,self._send_hello)

    def _send_hello(self):
        if self.mode=='HARDWARE' and self.port:
            self._write('HELLO')

    def _write(self, text):
        if not self.port: return False
        try:
            self.port.write((text+'\n').encode('ascii'))
            return True
        except Exception as exc:
            self._connection_fail(str(exc))
            return False

    def _close_port(self):
        if self.port is not None:
            try:self.port.close()
            except Exception:pass
        self.port=None
        self.arduino_ready=False

    def go_demo(self):
        self._close_port()
        self.mode='DEMO'
        self.mode_label.set('DEMO MODE')
        self.mode_tag.config(bg='#173d42',fg=GREEN)
        self.connect_btn.config(text='Arduino 연결')
        self.request=None
        self.pending_stage=None
        self.selected='NONE'
        self.hold_pct=0
        self.series.clear()
        self._history_signature=None
        self.demo_id=0
        self.history=[]
        self.center=(512,512)
        self.ema_fx=self.ema_fy=512.0
        self.event_label.set('가상 호출 버튼을 눌러 동작을 확인하세요. 그래프에는 모의 센서 데이터가 표시됩니다.')
        self._redraw()

    def _seed_demo(self):
        for _ in range(60):
            self._demo_adc()

    def _demo_adc(self):
        # Simulated ADC fluctuations for visualization only, not measured human tremor.
        spike_x = random.choice([0,0,0,0,0,random.randint(-95,95)])
        spike_y = random.choice([0,0,0,0,0,random.randint(-65,65)])
        rx=max(0,min(1023, round(512 + 18*math.sin(time.monotonic()*2.4) + random.gauss(0,34) + spike_x)))
        ry=max(0,min(1023, round(512 + 16*math.sin(time.monotonic()*1.7) + random.gauss(0,26) + spike_y)))
        # Arduino EMA alpha=0.30 every 25ms; this simulated sample uses 0.30 on each generated point.
        self.ema_fx+=0.30*(rx-self.ema_fx)
        self.ema_fy+=0.30*(ry-self.ema_fy)
        self._adc(rx,ry,round(self.ema_fx),round(self.ema_fy))

    def _adc(self,rx,ry,fx,fy):
        try:
            vals=[int(v) for v in (rx,ry,fx,fy)]
        except (TypeError,ValueError):return
        if not all(0<=v<=1023 for v in vals): return
        self.x_raw,self.y_raw,self.x_ema,self.y_ema=vals
        self.series.append(tuple(vals))

    def demo_request(self,code):
        if self.mode != 'DEMO':
            messagebox.showinfo('실물 모드', '실물 연결 중에는 가상 요청을 보낼 수 없습니다.\n가상 모드로 전환하면 테스트할 수 있습니다.')
            return
        if self.request and self.request['stage'] in ('WAIT','ACK','COMING'):
            if code!='SOS' or self.request['code']=='SOS':
                self.event_label.set('기존 요청 처리 중입니다. 긴급 호출만 우선 접수할 수 있습니다.')
                return
        self.demo_id+=1
        self.handle_line(f'REQ,{self.demo_id},{code},DEMO')

    def _add_request(self,rid,code,source,stage='WAIT',sync=False):
        if self.request and self.request['id']==rid and self.request['code']==code:
            self.request['stage']=stage
            return
        if self.request and self.request['stage'] not in ('DONE',):
            self.request['superseded']=True
        item={'id':rid,'code':code,'source':source,'stage':stage,
              'time':now_hms(),'created':time.monotonic(),'ack_seconds':None,
              'superseded':False}
        self.request=item
        self.history.insert(0,item)
        self.history=self.history[:200]
        if not sync:
            self.event_label.set(f'{now_hms()} · 새 요청 #{rid}: {CODES[code]} / 입력 방식 {source}\n환자 측 LED는 노란색 점멸 상태입니다.')
            self._play_alarm(code=='SOS')

    def handle_line(self,line):
        parts=line.strip().split(',')
        if not parts:return
        kind=parts[0]
        if kind=='READY':
            self.arduino_ready=True
            self.event_label.set('Arduino READY 수신. 실물 센서 데이터 수신 중입니다.')
        elif kind=='PING' and len(parts)>=3:
            self.arduino_ready=True
        elif kind=='ADC' and len(parts)>=5:
            self._adc(*parts[1:5])
        elif kind=='CAL' and len(parts)>=3:
            try:self.center=(int(parts[1]),int(parts[2]))
            except ValueError:pass
        elif kind=='SEL' and len(parts)>=2:
            self.selected=parts[1] if parts[1] in CODES else 'NONE'
        elif kind=='HOLD' and len(parts)>=3:
            self.hold_name=parts[1]
            try:self.hold_pct=max(0,min(100,int(parts[2])))
            except ValueError:self.hold_pct=0
            if len(parts)>=4 and parts[3]=='LOCKED':self.hold_pct=100
        elif kind=='REQ' and len(parts)>=4:
            try:rid=int(parts[1])
            except ValueError:return
            code=parts[2]
            if code in CODES:
                self._add_request(rid,code,parts[3],'WAIT')
        elif kind=='SYNC' and len(parts)>=5:
            try:rid=int(parts[1])
            except ValueError:return
            stage,code,src=parts[2:5]
            if stage=='IDLE': self.request=None
            elif code in CODES and stage in STAGES:
                self._add_request(rid,code,src,stage,sync=True)
        elif kind=='STATE' and len(parts)>=3:
            try:rid=int(parts[1])
            except ValueError:return
            stage=parts[2]
            if self.request and self.request['id']==rid and stage in STAGES:
                self._apply_stage(stage)
                self.pending_stage=None
        elif kind=='ERR' and len(parts)>=2:
            self.pending_stage=None
            self.event_label.set(f'Arduino 응답 오류: {",".join(parts[1:])}\n현재 요청 상태를 확인해 주세요.')

    def _apply_stage(self,stage):
        if not self.request:return
        req=self.request
        req['stage']=stage
        if stage=='ACK' and req['ack_seconds'] is None:
            req['ack_seconds']=round(time.monotonic()-req['created'],1)
        self.event_label.set(f'{now_hms()} · #{req["id"]} {CODES[req["code"]]}: {STAGES[stage]}\n환자용 상태 LED에도 변경 사항을 전달했습니다.' if self.mode=='HARDWARE' else
                             f'{now_hms()} · #{req["id"]} {CODES[req["code"]]}: {STAGES[stage]} (가상 시연)')

    def action(self,stage):
        if not self.request:return
        allowed={'ACK':'WAIT','COMING':'ACK','DONE':'COMING'}
        if self.request['stage']!=allowed[stage]:return
        if self.mode=='DEMO':
            self.handle_line(f'STATE,{self.request["id"]},{stage}')
        elif self.mode=='HARDWARE' and self.arduino_ready:
            if self._write(f'{stage},{self.request["id"]}'):
                self.pending_stage=stage
                self.pending_at=time.monotonic()
                self.event_label.set(f'{STAGES[stage]} 명령을 Arduino에 보냈습니다. 수신 확인(STATE)을 기다립니다.')
        self._redraw()

    def _play_alarm(self,emergency):
        if not self.sound_enabled.get():return
        def play():
            if sys.platform.startswith('win'):
                try:
                    import winsound
                    if emergency:
                        for freq,duration in [(920,180),(670,130),(920,180)]:
                            winsound.Beep(freq,duration)
                    else:
                        winsound.MessageBeep(winsound.MB_ICONASTERISK)
                except Exception: pass
            else:
                # On non-Windows platforms system bell may be suppressed by the OS.
                try:self.root.after(0,self.root.bell)
                except Exception:pass
        threading.Thread(target=play,daemon=True).start()
        self.last_alarm=time.monotonic()

    def _connection_fail(self,reason):
        self._close_port()
        self.mode='DISCONNECTED'
        self.mode_label.set('USB ERROR')
        self.event_label.set(f'USB 통신이 끊어졌습니다: {reason}\n환자 요청을 수신할 수 없습니다. 연결을 복구해 주세요.')
        self._redraw()

    def _poll_port(self):
        if self.port is None:return
        try:
            amount=min(self.port.in_waiting,4096)
            if amount:
                self.last_data=time.monotonic()
                self.rx+=self.port.read(amount)
                if len(self.rx)>16384:self.rx=b''
                while b'\n' in self.rx:
                    row,self.rx=self.rx.split(b'\n',1)
                    self.handle_line(row.decode('ascii','replace'))
            if time.monotonic()-self.last_data>4.5:
                self.arduino_ready=False
        except Exception as exc:
            self._connection_fail(str(exc))

    def _update_metrics(self):
        n=len(self.history)
        self.count_var.set(str(n))
        rt=[r['ack_seconds'] for r in self.history if r['ack_seconds'] is not None and not r.get('superseded')]
        self.avg_var.set(f'{statistics.mean(rt):.1f}초' if rt else '—')
        if self.request and self.request['stage']=='WAIT':
            elapsed=int(time.monotonic()-self.request['created'])
            self.elapsed_var.set(f'{elapsed//60:02d}:{elapsed%60:02d}')
        else:self.elapsed_var.set('—')
        self.raw_stat.config(text=f'{self.x_raw} / {self.y_raw}')
        self.filter_stat.config(text=f'{self.x_ema} / {self.y_ema}')
        if len(self.series)>=3:
            col=0 if self.axis=='X' else 1
            sample=list(self.series)[-30:]
            ra=[t[col] for t in sample]
            fa=[t[col+2] for t in sample]
            self.raw_jitter_stat.config(text=f'{statistics.mean(abs(b-a) for a,b in zip(ra,ra[1:])):.1f} ADC')
            self.filter_jitter_stat.config(text=f'{statistics.mean(abs(b-a) for a,b in zip(fa,fa[1:])):.1f} ADC')
        self.cal_label.set(f'중심 보정 X={self.center[0]} / Y={self.center[1]}  ·  EMA α=0.30')
        self.selection_label.set('조이스틱 방향 판정  :  '+CODES.get(self.selected,'선택 없음'))
        self.hold_progress['value']=self.hold_pct
        self.hold_label.set(f'1.5초 유지 판정  {self.hold_pct}%  ·  Arduino 알고리즘'
                            if self.mode=='HARDWARE' else
                            '가상 모드: 필터 데이터만 시연 (실제 유지 판정은 Arduino)')

    def _draw_graph(self):
        c=self.graph
        if not c.winfo_exists():return
        w=c.winfo_width()
        h=c.winfo_height()
        if w<30:return
        c.delete('all')
        padl,padr,padt,padb=44,13,12,19
        gx=w-padl-padr;gy=h-padt-padb
        vals=list(self.series)
        idx=0 if self.axis=='X' else 1
        shown=[s[i] for s in vals for i in (idx,idx+2)]
        if shown and all(320<=v<=720 for v in shown):
            vmin,vmax=320,720
            marks=(320,420,520,620,720)
            mode='중립 구간 확대'
        else:
            vmin,vmax=0,1023
            marks=(0,256,512,768,1023)
            mode='ADC 전체 범위'
        for val in marks:
            y=padt+gy*(1-(val-vmin)/(vmax-vmin))
            c.create_line(padl,y,w-padr,y,fill='#304058',dash=(3,5))
            c.create_text(padl-7,y,text=str(val),anchor='e',fill=MUTED,font=(FONT,8))
        c.create_text(w-12,h-6,text=mode,anchor='e',fill=MUTED,font=(FONT,8))
        if len(vals)<2:return
        for col,color,width in ((idx,BLUE,2),(idx+2,GREEN,3)):
            pts=[]
            for i,sample in enumerate(vals):
                x=padl+gx*i/max(1,len(vals)-1)
                y=padt+gy*(1-(sample[col]-vmin)/(vmax-vmin))
                pts.extend((x,y))
            c.create_line(*pts,fill=color,width=width,smooth=False)

    def _render_history(self):
        signature = tuple((r['id'],r['stage'],r['ack_seconds'],r.get('superseded')) for r in self.history[:40])
        if signature == self._history_signature:
            return
        self._history_signature = signature
        existing=self.hist.get_children()
        for item in existing:self.hist.delete(item)
        for r in self.history[:40]:
            label='교체됨' if r.get('superseded') else STAGES.get(r['stage'],r['stage'])
            duration=f'{r["ack_seconds"]:.1f}' if r['ack_seconds'] is not None else '—'
            self.hist.insert('','end',values=(r['time'],CODES.get(r['code'],r['code']),label,duration))

    def _redraw(self):
        active=self.request
        self.conn_label.config(text='● 시뮬레이션' if self.mode=='DEMO' else
                               ('● USB 연결 정상' if self.arduino_ready and self.mode=='HARDWARE' else
                               '● 연결 대기/오류'),
                               fg=GREEN if self.mode=='DEMO' else (CYAN if self.arduino_ready else RED))
        if active:
            code=active['code'];stage=active['stage']
            self.case_title.config(text=CODES.get(code,code),fg=RED if code=='SOS' and stage=='WAIT' else WHITE)
            self.case_badge.config(text='🚨 긴급 미확인' if code=='SOS' and stage=='WAIT' else STAGES.get(stage,stage),
                                   fg='#fff' if code=='SOS' and stage=='WAIT' else AMBER if stage=='WAIT' else GREEN,
                                   bg=RED_BG if code=='SOS' and stage=='WAIT' else '#28405c')
            self.case_info.config(text=f'#{active["id"]}  ·  {active["time"]}  ·  {active["source"]} 입력  ·  {STAGES.get(stage,stage)}')
            self.patient_text.config(text={'WAIT':'요청이 전송되었습니다',
                                          'ACK':'간호사가 요청을 확인했습니다',
                                          'COMING':'간호사가 오고 있습니다',
                                          'DONE':'요청이 처리되었습니다'}.get(stage,'대기 중'),
                                     fg=AMBER if stage=='WAIT' else BLUE if stage=='ACK' else GREEN)
        else:
            self.case_title.config(text='새로운 호출을 기다리고 있습니다',fg=WHITE)
            self.case_info.config(text='조이스틱 1.5초 자동 호출 → 노트북 요청 수신 → 양방향 상태 변경')
            self.case_badge.config(text='대기',fg=BLUE,bg='#23435d')
            self.patient_text.config(text='요청 대기 중',fg=BLUE)
        emergency=bool(active and active['code']=='SOS' and active['stage']=='WAIT')
        if emergency:
            self.alert.config(bg='#8a2034',highlightbackground=RED)
            self.alert_title.config(bg='#8a2034',text='🚨 긴급 도움 요청 · 즉시 확인 필요',fg='#ffffff')
            self.alert_sub.config(bg='#8a2034',text='미확인 상태 · 반복 경보 작동',fg='#ffe0e4')
        elif active and active['stage']=='WAIT':
            self.alert.config(bg='#403521',highlightbackground=AMBER)
            self.alert_title.config(bg='#403521',text='● 일반 요청 확인 대기',fg=AMBER)
            self.alert_sub.config(bg='#403521',text=f'{CODES.get(active["code"])} · 간호사 접수 대기',fg='#f9dfa4')
        else:
            self.alert.config(bg='#1a3440',highlightbackground='#285a72')
            self.alert_title.config(bg='#1a3440',text='✓ 관제 시스템 정상',fg=CYAN)
            self.alert_sub.config(bg='#1a3440',text='대기 중 · 요청이 들어오면 여기에 표시됩니다',fg=MUTED)
        for stage,btn,required in [('ACK',self.ack_btn,'WAIT'),('COMING',self.coming_btn,'ACK'),('DONE',self.done_btn,'COMING')]:
            ok=bool(active and active['stage']==required and not self.pending_stage and
                    (self.mode=='DEMO' or self.arduino_ready))
            btn.config(state='normal' if ok else 'disabled')
        self._render_history()
        self._render_leds()

    def _render_leds(self):
        stage=self.request['stage'] if self.request else 'IDLE'
        for name,(c,oval,color) in self.leds.items():
            on=(name=='yellow' and stage=='WAIT' and self.flash) or (name=='blue' and stage=='ACK') or \
               (name=='green' and (stage=='DONE' or (stage=='COMING' and self.flash)))
            c.itemconfig(oval,fill=color if on else '#28354b')

    def _tick(self):
        now=time.monotonic()
        if self.mode=='DEMO' and now-self.last_graph>=0.16:
            self._demo_adc()
        elif self.mode=='HARDWARE':
            self._poll_port()
        if self.pending_stage and now-self.pending_at>2.5:
            self.pending_stage=None
            self.event_label.set('Arduino 상태 확인 응답이 지연되고 있습니다. USB 연결과 응답 로그를 점검하세요.')
        emergency=bool(self.request and self.request['code']=='SOS' and self.request['stage']=='WAIT')
        if emergency and now-self.last_alarm>2.8:
            self._play_alarm(True)
        if now-self.last_alert_toggle>.4:
            self.flash=not self.flash
            self.last_alert_toggle=now
            self._render_leds()
        self._update_metrics()
        if now-self.last_graph>=0.16:
            self.last_graph=now
            self._draw_graph()
        self._redraw()
        self.root.after(120,self._tick)

    def export_csv(self):
        if not self.history:
            messagebox.showinfo('기록 없음','저장할 요청 기록이 없습니다. 가상 요청을 보내거나 실제 Arduino 호출을 수신하세요.')
            return
        filepath=filedialog.asksaveasfilename(title='CareTalk 요청 기록 CSV 저장',defaultextension='.csv',
                                             filetypes=[('CSV 파일','*.csv')],initialfile=f'CareTalk_Log_{datetime.now():%Y%m%d_%H%M%S}.csv')
        if not filepath:return
        try:
            with open(filepath,'w',encoding='utf-8-sig',newline='') as f:
                writer=csv.writer(f)
                writer.writerow(['요청번호','시각','요청 종류','입력 방식','처리 상태','접수까지 경과(초)','우선 호출로 교체'])
                for r in reversed(self.history):
                    writer.writerow([r['id'],r['time'],CODES.get(r['code'],r['code']),r['source'],
                                     STAGES.get(r['stage'],r['stage']),r['ack_seconds'] if r['ack_seconds'] is not None else '',
                                     '예' if r.get('superseded') else '아니요'])
            self.event_label.set('CSV 파일 저장 완료: '+filepath)
        except Exception as exc:
            messagebox.showerror('저장 실패',str(exc))

    def close(self):
        self._close_port()
        self.root.destroy()


def main():
    root=tk.Tk()
    app=CareTalkDashboard(root)
    root.mainloop()


if __name__=='__main__':
    main()
