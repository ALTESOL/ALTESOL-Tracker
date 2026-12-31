"""ALTESOL Tracker desktop widget for Windows."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from PIL import ImageTk

import design
from tracker_core import Store, Tracker, Probe
from windows_adapter import InstanceLock, WindowsProbe, ON_WINDOWS, data_dir, startup_enabled, set_startup


class Application:
    def __init__(self, root: tk.Tk, demo=False, enable_autostart=False):
        self.root, self.demo = root, demo
        self.lock = None
        self.engine = None
        self.probe = None
        self.tray = None
        self.tray_ready = False
        self.messages = queue.Queue()
        self.closed = False
        self.hover = ""
        self.drag_origin = None
        self.settings_window = None
        self.last_photo = None
        self.last_render = None
        self.demo_paused = False
        self.idle_minutes = 3
        self.goal = 20
        self.topmost = False
        self.status = "active" if demo else "waiting"
        if not demo:
            self.lock = InstanceLock()
            try:
                self.engine = Tracker(Store(data_dir() / "activity.sqlite3"))
                self.idle_minutes = self._number("idle_minutes",3,1,60)
                self.goal = self._number("weekly_goal",20,0,168)
                self.topmost = self.engine.store.get("always_on_top") == "1"
                self.engine.idle_minutes = self.idle_minutes
                self.probe = WindowsProbe()
                if enable_autostart:
                    try:
                        set_startup(True)
                    except OSError as e:
                        logging.exception("Autostart could not be enabled")
                        messagebox.showwarning("Автозапуск",f"Не удалось включить автозапуск: {e}",parent=root)
            except Exception:
                self.lock.close()
                if self.engine:
                    self.engine.close()
                raise
        self.snapshot = design.demo_snapshot() if demo else self.engine.snapshot()
        root.title("ALTESOL Tracker")
        root.configure(bg=design.BG)
        root.resizable(False,False)
        root.overrideredirect(True)
        root.attributes("-topmost",self.topmost)
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        self.canvas = tk.Canvas(root,width=design.W,height=design.H,bg=design.BG,
                                highlightthickness=0,borderwidth=0)
        self.canvas.pack()
        self.image_id = self.canvas.create_image(0,0,anchor="nw")
        self.canvas.bind("<Motion>",self.motion)
        self.canvas.bind("<Leave>",self.leave)
        self.canvas.bind("<ButtonPress-1>",self.press)
        self.canvas.bind("<B1-Motion>",self.drag)
        self.canvas.bind("<ButtonRelease-1>",self.release)
        root.bind("<Escape>",lambda event:self.hide())
        root.bind("<Map>",self.on_map,add="+")
        self.position()
        self.paint()
        if not demo:
            self.start_tray()
        root.after(100,self.handle_messages)
        root.after(100,self.tick)

    def _number(self,key,default,mn,mx):
        try:return max(mn,min(mx,int(self.engine.store.get(key))))
        except (ValueError,TypeError):return default

    def position(self):
        sw,sh=self.root.winfo_screenwidth(),self.root.winfo_screenheight()
        x,y=max(0,sw-design.W-24),max(0,min(65,sh-design.H-54))
        if self.engine:
            try:
                x=int(self.engine.store.get("window_x"))
                y=int(self.engine.store.get("window_y"))
            except ValueError:
                pass
        x=max(0,min(x,sw-design.W))
        y=max(0,min(y,sh-design.H))
        self.root.geometry(f"{design.W}x{design.H}+{x}+{y}")

    def paint(self):
        if self.closed or self.root.state()=="withdrawn":
            return
        key=(self.snapshot,self.status,self.goal,self.hover)
        if key==self.last_render:
            return
        self.last_render=key
        image=design.render_widget(self.snapshot,self.status,self.goal,self.demo,self.hover)
        self.last_photo=ImageTk.PhotoImage(image)
        self.canvas.itemconfigure(self.image_id,image=self.last_photo)

    @staticmethod
    def hit(x,y):
        for name,(x1,y1,x2,y2) in design.BUTTONS.items():
            if x1<=x<=x2 and y1<=y<=y2:
                return name
        return ""

    def motion(self,event):
        h=self.hit(event.x,event.y)
        if h!=self.hover:
            self.hover=h
            self.canvas.configure(cursor="hand2" if h else "")
            self.paint()

    def leave(self,_event):
        if self.hover:
            self.hover=""
            self.canvas.configure(cursor="")
            self.paint()

    def press(self,event):
        h=self.hit(event.x,event.y)
        if h:
            {"settings":self.settings,"hide":self.hide,"close":self.close_window,
             "pause":self.toggle_pause,"export":self.export}[h]()
        elif event.y<58:
            self.drag_origin=(event.x_root-self.root.winfo_x(),event.y_root-self.root.winfo_y())

    def drag(self,event):
        if not self.drag_origin:
            return
        ox,oy=self.drag_origin
        x=max(0,min(event.x_root-ox,self.root.winfo_screenwidth()-design.W))
        y=max(0,min(event.y_root-oy,self.root.winfo_screenheight()-design.H))
        self.root.geometry(f"+{x}+{y}")

    def release(self,_event):
        if self.drag_origin and self.engine:
            store=self.engine.store
            store.set("window_x",str(self.root.winfo_x()))
            store.set("window_y",str(self.root.winfo_y()))
        self.drag_origin=None

    def tick(self):
        if self.closed:
            return
        if not self.demo:
            try:
                try:p=self.probe.poll()
                except OSError:p=Probe(False,0,False)
                self.status=self.engine.tick(p)
                self.snapshot=self.engine.snapshot()
            except Exception:
                logging.exception("Tick failed; temporarily not counting.")
                self.engine.last=None
                self.status="unavailable"
            self.paint()
        self.root.after(1000,self.tick)

    def toggle_pause(self):
        if self.demo:
            self.demo_paused=not self.demo_paused
            self.status="paused" if self.demo_paused else "active"
        else:
            self.engine.set_paused(not self.engine.paused)
            self.status=self.engine.status
            self.snapshot=self.engine.snapshot()
        self.paint()

    def start_tray(self):
        try:
            import pystray
            menu=pystray.Menu(
                pystray.MenuItem("Открыть",lambda *_:self.messages.put("show"),default=True),
                pystray.MenuItem("Пауза / Продолжить",lambda *_:self.messages.put("pause")),
                pystray.MenuItem("Выйти",lambda *_:self.messages.put("quit")),
            )
            icon=pystray.Icon("ALTESOLTracker",design.tray_image(),"ALTESOL Tracker",menu)
            def setup(tray_icon):
                try:
                    tray_icon.visible=True
                except Exception:
                    logging.exception("System tray could not show its icon")
                    self.messages.put("tray_failed")
                    try:tray_icon.stop()
                    except Exception:logging.exception("Failed to stop tray")
                else:
                    self.messages.put("tray_ready")

            def run():
                try:icon.run(setup=setup)
                except Exception:
                    logging.exception("System tray failed")
                finally:
                    self.messages.put("tray_failed")
            self.tray=icon
            threading.Thread(target=run,daemon=True,name="altesol-tray").start()
        except Exception:
            self.tray=None
            self.tray_ready=False
            logging.exception("System tray not available")

    def handle_messages(self):
        if self.closed:
            return
        try:
            while True:
                action=self.messages.get_nowait()
                if action=="tray_ready":
                    if self.tray is not None:
                        self.tray_ready=True
                        if self.root.state()=="iconic":
                            self.root.withdraw()
                elif action=="tray_failed":
                    self.tray_ready=False
                    self.tray=None
                    self.show()
                elif action=="show":self.show()
                elif action=="pause":self.toggle_pause()
                elif action=="quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(100,self.handle_messages)

    def close_window(self):
        if self.closed:return
        if self.demo:
            self.quit()
        elif self.tray is not None:
            self.hide()
        elif messagebox.askyesno("ALTESOL Tracker",
                "Системный трей недоступен. Завершить программу и остановить учёт времени?",
                parent=self.root):
            self.quit()

    def hide(self):
        if self.closed:return
        if self.tray_ready:
            self.root.withdraw()
        else:
            # Fallback keeps a recoverable taskbar window.
            self.root.overrideredirect(False)
            self.root.iconify()

    def show(self):
        if self.closed:return
        self.root.deiconify()
        self.root.overrideredirect(True)
        self.root.lift()
        self.last_render=None
        self.paint()

    def on_map(self,event):
        if event.widget is self.root and not self.closed:
            self.root.after_idle(lambda: self.root.overrideredirect(True) if not self.closed and self.root.state()=="normal" else None)

    def export(self):
        if self.demo:
            messagebox.showinfo("ALTESOL Tracker","Демонстрационные данные не экспортируются.",parent=self.root)
            return
        from datetime import date
        filename=filedialog.asksaveasfilename(
            parent=self.root,title="Сохранить итоги практики",
            defaultextension=".png",filetypes=[("PNG", "*.png")],
            initialfile=f"ALTESOL_{date.today().isoformat()}.png")
        if filename:
            try:
                design.export_card(self.engine.snapshot(),filename,self.goal)
                messagebox.showinfo("Экспорт","Карточка сохранена.",parent=self.root)
            except Exception as e:
                logging.exception("Export failed")
                messagebox.showerror("Экспорт",str(e),parent=self.root)

    def settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        win=tk.Toplevel(self.root)
        self.settings_window=win
        win.title("Настройки ALTESOL")
        win.configure(bg=design.BG,padx=22,pady=20)
        win.resizable(False,False)
        win.transient(self.root)
        if self.topmost:win.attributes("-topmost",True)
        colors={"bg":design.BG,"fg":design.WHITE}
        tk.Label(win,text="Настройки",font=("Segoe UI",18,"bold"),**colors).pack(anchor="w",pady=(0,12))
        tk.Label(win,text="Пауза после неактивности (минуты)",font=("Segoe UI",10),**colors).pack(anchor="w")
        idle=tk.StringVar(value=str(self.idle_minutes))
        goal=tk.StringVar(value=str(self.goal))
        top=tk.BooleanVar(value=self.topmost)
        auto=tk.BooleanVar(value=startup_enabled() if not self.demo else False)
        def entry(var):
            return tk.Entry(win,textvariable=var,font=("Segoe UI",13),width=10,bg=design.CARD2,
                            fg=design.WHITE,insertbackground=design.PURPLE,relief="flat",
                            highlightthickness=1,highlightbackground=design.BORDER,highlightcolor=design.PURPLE)
        entry(idle).pack(anchor="w",pady=(5,4),ipady=6)
        tk.Label(win,text="1–60 минут. Пока ты читаешь код, таймер\nпродолжает идти до указанного порога.",
                 font=("Segoe UI",9),fg=design.MUTED,bg=design.BG,justify="left").pack(anchor="w",pady=(0,15))
        tk.Label(win,text="Цель на неделю (часов, 0 — без цели)",font=("Segoe UI",10),**colors).pack(anchor="w")
        entry(goal).pack(anchor="w",pady=(5,12),ipady=6)
        for label,var in [("Показывать поверх окон",top),("Запускать вместе с Windows",auto)]:
            cb=tk.Checkbutton(win,text=label,variable=var,bg=design.BG,fg=design.WHITE,
                              activebackground=design.BG,activeforeground=design.PURPLE,
                              selectcolor=design.CARD2,highlightthickness=0,
                              font=("Segoe UI",10))
            cb.pack(anchor="w",pady=4)
        tk.Label(win,text="Данные хранятся только на твоём ПК.\nТрекер не записывает нажатия клавиш и код.",
                 font=("Segoe UI",9),fg=design.MUTED,bg=design.BG,justify="left").pack(anchor="w",pady=(14,12))
        def save():
            try:
                i=int(idle.get());g=int(goal.get())
                if not 1<=i<=60 or not 0<=g<=168:raise ValueError
            except ValueError:
                messagebox.showwarning("Значения","Пауза: от 1 до 60 минут. Цель: от 0 до 168 часов.",parent=win)
                return
            try:
                if not self.demo:
                    if bool(auto.get())!=startup_enabled():
                        set_startup(bool(auto.get()))
                    self.engine.store.set("idle_minutes",str(i))
                    self.engine.store.set("weekly_goal",str(g))
                    self.engine.store.set("always_on_top","1" if top.get() else "0")
                    self.engine.idle_minutes=i
                    self.engine.last=None
                self.idle_minutes=i
                self.goal=g
                self.topmost=bool(top.get())
                self.root.attributes("-topmost",self.topmost)
                self.last_render=None
                self.paint()
                win.destroy()
            except Exception as e:
                logging.exception("Settings save failed")
                messagebox.showerror("Настройки",str(e),parent=win)
        tk.Button(win,text="Сохранить",command=save,bg="#513588",fg=design.WHITE,
                  activebackground="#7148BE",activeforeground=design.WHITE,
                  font=("Segoe UI",11,"bold"),relief="flat",padx=20,pady=8).pack(anchor="w")
        win.update_idletasks()
        x=max(0,min(self.root.winfo_x()-win.winfo_width()-12,self.root.winfo_screenwidth()-win.winfo_width()))
        y=max(0,min(self.root.winfo_y(),self.root.winfo_screenheight()-win.winfo_height()))
        win.geometry(f"+{x}+{y}")
        win.lift()

    def quit(self):
        if self.closed:return
        self.closed=True
        try:
            if self.engine:
                self.engine.close()
        except Exception:
            logging.exception("Could not save final activity")
        if self.tray:
            try:self.tray.stop()
            except Exception:logging.exception("Tray stop failed")
        if self.lock:self.lock.close()
        self.root.destroy()


def main():
    parser=argparse.ArgumentParser(description="ALTESOL Tracker")
    parser.add_argument("--demo",action="store_true",help="GUI with example data; no personal database")
    parser.add_argument("--preview",type=Path,help="Render a demo PNG without a GUI")
    parser.add_argument("--enable-autostart",action="store_true",help="Enable Windows startup on this launch")
    args=parser.parse_args()
    if args.preview:
        design.render_widget(design.demo_snapshot(),"active",20,True).save(args.preview)
        return
    if not ON_WINDOWS and not args.demo:
        parser.error("Live tracking requires Windows 10/11. Use --preview or --demo elsewhere.")
    if not args.demo:
        folder=data_dir()
        folder.mkdir(parents=True,exist_ok=True)
        logging.basicConfig(filename=folder/"tracker.log",level=logging.WARNING,
                            format="%(asctime)s %(levelname)s %(message)s",encoding="utf-8")
    root=tk.Tk()
    root.withdraw()
    try:
        app=Application(root,args.demo,args.enable_autostart)
        app.show()
        root.mainloop()
    except Exception as e:
        logging.exception("Startup failed")
        messagebox.showerror("ALTESOL Tracker",str(e),parent=root)
        try:root.destroy()
        except tk.TclError:pass


if __name__=="__main__":
    main()
