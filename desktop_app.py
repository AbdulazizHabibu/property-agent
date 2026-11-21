"""Chat-first desktop UI. All network work runs outside the UI thread."""
import json
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from openai import OpenAI, APIConnectionError, APIStatusError, APITimeoutError
from config import get_api_key, get_haven_api_key
from chat_once import answer_once

BG = '#f5f5f0'
INK = '#223d35'


class PropertyChat:
    def __init__(self, root, responder=answer_once, staff=False):
        self.root = root
        self.responder = responder
        self.staff = staff
        self.history = []
        self.events = queue.Queue()
        self.pending_reviews = []
        self.busy = False
        self.generation = 0
        self.labels = []
        self.started = 0
        root.title('Haven Staff | Operations' if staff else 'Haven | Your property assistant')
        root.geometry(f'{min(960, root.winfo_screenwidth()-80)}x{min(780, root.winfo_screenheight()-100)}')
        root.minsize(520, 420)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('Send.TButton', background='#255747', foreground='white', borderwidth=0, padding=(18, 12), font=('Segoe UI', 11, 'bold'))
        style.map('Send.TButton', background=[('active', '#193d31')])
        style.configure('Quiet.TButton', background=BG, foreground=INK, borderwidth=0, padding=10, font=('Segoe UI', 10))

        # Pack the composer first to reserve its space on smaller windows.
        footer = tk.Frame(root, bg=BG, padx=24, pady=14)
        footer.pack(side='bottom', fill='x')
        composer = tk.Frame(footer, bg='white', highlightbackground='#d5ddd5', highlightthickness=1, padx=10, pady=8)
        composer.pack(fill='x')
        self.send_button = ttk.Button(composer, text='Send', style='Send.TButton', command=self.send_or_stop)
        self.send_button.pack(side='right', padx=(10, 0))
        self.message_entry = tk.Text(composer, height=2, wrap='word', font=('Segoe UI', 12), bg='white', fg=INK, relief='flat', padx=6, pady=5)
        self.message_entry.pack(side='left', fill='x', expand=True)
        self.message_entry.bind('<Return>', self.enter)
        self.status = tk.StringVar(value='Enter to send  ·  Shift + Enter for a new line')
        tk.Label(footer, textvariable=self.status, bg=BG, fg='#6d7c72', font=('Segoe UI', 9), anchor='w').pack(fill='x', pady=(7, 0))
        header = tk.Frame(root, bg=BG, padx=24, pady=18)
        header.pack(fill='x')
        ttk.Button(header, text='+ New chat', style='Quiet.TButton', command=self.reset).pack(side='right')
        tk.Label(header, text='haven', bg=BG, fg=INK, font=('Segoe UI', 25, 'bold')).pack(side='left')
        tk.Label(header, text='  /  Staff operations' if staff else '  /  Your property assistant', bg=BG, fg='#718176', font=('Segoe UI', 11)).pack(side='left')
        body = tk.Frame(root, bg=BG)
        body.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient='vertical', command=self.canvas.yview)
        scrollbar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.messages = tk.Frame(self.canvas, bg=BG, padx=24, pady=12)
        self.window_id = self.canvas.create_window((0, 0), window=self.messages, anchor='nw')
        self.messages.bind('<Configure>', lambda event: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', self.resize)
        root.bind('<MouseWheel>', lambda event: self.canvas.yview_scroll(-int(event.delta / 120), 'units'))
        self.welcome()
        self.poll_id = root.after(100, self.poll)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.message_entry.focus_set()

    def resize(self, event):
        self.canvas.itemconfigure(self.window_id, width=event.width)
        for label in self.labels:
            label.configure(wraplength=max(240, int(event.width * .78)-55))

    def append(self, speaker, text):
        row = tk.Frame(self.messages, bg=BG)
        row.pack(fill='x', pady=(0, 16))
        user = speaker == 'You'
        bubble = tk.Frame(row, bg='#e1ece2' if user else 'white', padx=18, pady=14)
        bubble.pack(side='right' if user else 'left', anchor='e' if user else 'w')
        tk.Label(bubble, text=speaker, bg=bubble['bg'], fg='#547162', font=('Segoe UI', 9, 'bold')).pack(anchor='w', pady=(0, 6))
        label = tk.Label(bubble, text=str(text).replace('**', ''), bg=bubble['bg'], fg=INK,
                         justify='left', anchor='w', wraplength=max(240, int(self.canvas.winfo_width()*.78)-55), font=('Segoe UI', 12))
        label.pack(anchor='w')
        self.labels.append(label)
        self.root.update_idletasks()
        self.canvas.yview_moveto(1)

    def welcome(self):
        if self.staff:
            self.append('Haven Staff', 'Manage enquiries, viewings, applications, maintenance and follow-up drafts. Try: Show new enquiries.\n\nChanges require your review. Drafts are never sent. This local workspace is for the operator of this computer.')
            return
        self.append('Haven', 'Let’s find a place that feels right.\n\nTell me what you have in mind — buying, renting, or simply exploring your options.')

    def enter(self, event):
        if event.state & 1:
            return None
        if not self.busy:
            self.send()
        return 'break'

    def send_or_stop(self):
        if self.busy:
            self.stop()
        else:
            self.send()

    def cancel_reviews(self):
        for review in self.pending_reviews:
            review['approved'] = False
            review['done'].set()
        self.pending_reviews.clear()

    def stop(self):
        self.cancel_reviews()
        self.generation += 1
        self.finish()
        self.append('Haven', 'Stopped waiting for that reply. Any action already approved may still complete; check the website before retrying.')
        # The HTTP request may still finish and incur usage; its result is discarded.

    def reset(self):
        self.cancel_reviews()
        self.generation += 1
        self.history.clear()
        self.finish()
        for child in self.messages.winfo_children():
            child.destroy()
        self.labels.clear()
        self.message_entry.delete('1.0', 'end')
        self.welcome()

    def send(self):
        if self.busy:
            return
        message = self.message_entry.get('1.0', 'end').strip()
        if not message:
            return
        key = get_api_key()
        if not key:
            self.append('Setup needed', 'Add OPENAI_API_KEY to your .env file and save it, then try again.')
            return
        haven_key = get_haven_api_key()
        if key in message or (haven_key and haven_key in message) or message.startswith(('sk-', 'hr_ai_')):
            self.message_entry.delete('1.0', 'end')
            self.append('Haven', 'Please keep API keys in .env rather than sending them as messages.')
            return
        self.append('You', message)
        self.message_entry.delete('1.0', 'end')
        self.busy = True
        self.started = time.monotonic()
        self.stage = 'Thinking'
        self.send_button.configure(text='Stop')
        self.status.set('Thinking…')
        self.generation += 1
        threading.Thread(target=self.request, args=(message, key, list(self.history), self.generation), daemon=True).start()

    def request(self, message, key, history, generation):
        def notify(result):
            self.events.put((generation, 'results', result))
        def approve(review):
            pending = {'review': review, 'done': threading.Event(), 'approved': False}
            self.events.put((generation, 'approval', pending))
            if not pending['done'].wait(120):
                pending['done'].set()
                return False
            return pending['approved'] and generation == self.generation
        try:
            with OpenAI(api_key=key, max_retries=0, timeout=40) as client:
                options = {'approve_action': approve} if self.staff else {}
                answer = self.responder(client, message, history, on_search=notify, **options)
            self.events.put((generation, 'answer', (answer, history)))
        except APITimeoutError:
            self.events.put((generation, 'error', 'The reply took too long. Please send your message again.'))
        except APIConnectionError:
            self.events.put((generation, 'error', 'I couldn’t connect right now. Check your internet connection and try again.'))
        except APIStatusError as error:
            text = 'Your API credits are exhausted. Please check your OpenAI balance.' if error.code == 'credit_balance_exhausted' else f'The AI service rejected the request (HTTP {error.status_code}). Please check your API access and try again.'
            self.events.put((generation, 'error', text))
        except Exception as error:
            # Type only: never record credentials, request bodies or raw exceptions.
            self.events.put((generation, 'error', f'The reply could not be completed ({type(error).__name__}). Please try again.'))

    def review_action(self, details):
        dialog = tk.Toplevel(self.root)
        dialog.title('Review Haven action')
        dialog.geometry('680x520')
        dialog.transient(self.root)
        accepted = [False]
        tk.Label(dialog, text='Review the exact action before approving.', font=('Segoe UI', 12, 'bold')).pack(pady=12)
        buttons = tk.Frame(dialog)
        buttons.pack(side='bottom', fill='x', padx=16, pady=14)
        def approve():
            accepted[0] = True
            dialog.destroy()
        ttk.Button(buttons, text='Cancel', command=dialog.destroy).pack(side='right')
        ttk.Button(buttons, text='Approve action', command=approve).pack(side='right', padx=10)
        text = ScrolledText(dialog, wrap='word', font=('Segoe UI', 11), padx=14, pady=14)
        text.pack(fill='both', expand=True, padx=16)
        text.insert('end', details + '\n\nDrafts are saved, not sent. Viewing changes are proposals only.')
        text.configure(state='disabled')
        dialog.grab_set()
        self.root.wait_window(dialog)
        return accepted[0]

    def finish(self):
        self.busy = False
        self.send_button.configure(text='Send')
        self.status.set('Enter to send  ·  Shift + Enter for a new line')
        self.message_entry.focus_set()

    def poll(self):
        try:
            while True:
                generation, kind, value = self.events.get_nowait()
                if generation != self.generation:
                    if kind == 'approval':
                        value['done'].set()
                    continue
                if kind == 'approval':
                    if value['done'].is_set():
                        continue
                    self.pending_reviews.append(value)
                    review = value['review']
                    details = json.dumps(review, indent=2, ensure_ascii=False)
                    accepted = self.review_action(details)
                    if not value['done'].is_set() and generation == self.generation:
                        value['approved'] = accepted
                    value['done'].set()
                    if value in self.pending_reviews:
                        self.pending_reviews.remove(value)
                    self.started = time.monotonic()
                elif kind == 'answer':
                    answer, history = value
                    self.append('Haven', answer or 'No reply was returned. Please try again.')
                    self.history = history
                    self.finish()
                elif kind == 'error':
                    self.append('Haven', value)
                    self.finish()
                elif kind == 'results':
                    self.stage = 'Preparing your reply'
                    # Tool results go to the model; only its final answer is shown.
        except queue.Empty:
            pass
        except Exception as error:
            self.finish()
            self.append('Haven', f'I couldn’t display part of the response ({type(error).__name__}). Please retry.')
        finally:
            if self.busy:
                elapsed = int(time.monotonic()-self.started)
                self.status.set(f'{self.stage}{"." * (elapsed % 3 + 1)}  {elapsed}s')
                if elapsed >= 150:
                    self.stop()
            self.poll_id = self.root.after(100, self.poll)

    def close(self):
        self.cancel_reviews()
        self.generation += 1
        self.root.after_cancel(self.poll_id)
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    PropertyChat(root)
    root.mainloop()
