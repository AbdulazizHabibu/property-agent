"""Explicit simulation selector, never a login or production role selector."""
import tkinter as tk
from tkinter import ttk
from desktop_app import PropertyChat
from role_agent import RoleSession
from role_simulation import demo_context


class RoleChat(PropertyChat):
    def __init__(self, root, session):
        self.session=session
        super().__init__(root,responder=session.answer,staff=True)
        root.title('SIMULATION | Haven '+session.context.role.title())

    def welcome(self):
        self.append('SIMULATION - '+self.session.context.role.title(),
                    'Fictional records only. This is not a website login. AI replies use your OpenAI credits.\n\n'
                    'Try searching properties or asking which records you can access. '
                    'You cannot change your role by typing in this chat.')


def main():
    root=tk.Tk();root.title('Haven role simulator');root.geometry('560x380')
    ttk.Label(root,text='Test the four assistants',font=('Segoe UI',20,'bold')).pack(pady=20)
    ttk.Label(root,text='SIMULATION ONLY - no live Haven reads or changes.\nRole selection here does not authenticate a website user.\nEach window has separate fictional data and conversation history.',justify='center').pack(pady=10)
    def launch(role):
        window=tk.Toplevel(root)
        RoleChat(window,RoleSession(demo_context(role)))
    for role in ('guest','tenant','landlord','admin'):
        ttk.Button(root,text=role.title()+' simulation',command=lambda r=role:launch(r)).pack(fill='x',padx=80,pady=5)
    root.mainloop()

if __name__=='__main__':main()
