"""Local operator application. Not a public website authentication boundary."""
import tkinter as tk
from desktop_app import PropertyChat
from staff_agent import answer_staff

if __name__ == '__main__':
    root = tk.Tk()
    PropertyChat(root, responder=answer_staff, staff=True)
    root.mainloop()
