import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import psycopg2  # Cloud Driver
from datetime import datetime, timedelta
import os
import sys
import subprocess
import shutil
import webbrowser
import urllib.parse
import re
from tkinter import filedialog
import threading # Added for smooth login
import json
import hashlib


# --- EXTERNAL LIBRARIES CHECK ---
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.lib import colors
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
except ImportError as e:
    messagebox.showerror("Dependency Error", f"Missing library: {e}\nPlease run: pip install reportlab matplotlib psycopg2-binary")
    sys.exit()

# ======================================================
# OPTIXCRAFTER PRO v6.0 - CLOUD EDITION (FINAL FIXED)
# ======================================================

# ⚠️ DATABASE CONNECTION STRING
DB_URI = "postgresql://postgres:8T11RgIMkDCD5541@db.kwmgdddnzntenrugyjik.supabase.co:6543/postgres"


def get_app_path():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

APP_PATH = get_app_path()
BILLS_DIR = os.path.join(APP_PATH, 'bills')
REPORTS_DIR = os.path.join(APP_PATH, 'reports')
BACKUP_DIR = os.path.join(APP_PATH, 'backups')

for d in [BILLS_DIR, REPORTS_DIR, BACKUP_DIR]:
    os.makedirs(d, exist_ok=True)

# --- GLOBAL CART DATA STORAGE ---
cart_data = []  # Stores the full details (including hidden Rx) for each item
current_temp_rx = {} # Temporarily holds power data

# ---------------- DATABASE CONNECTION ----------------
try:
    # We keep one main connection for reading
    conn = psycopg2.connect(DB_URI)
    cursor = conn.cursor()
    print("✅ Connected to Supabase Cloud Successfully!")
except Exception as e:
    messagebox.showerror("Connection Error", f"Could not connect to Cloud Database.\n\nError: {e}")
    sys.exit()

# --- ASYNC HELPER (PREVENTS FREEZING) ---
def run_async(task):
    threading.Thread(target=task, daemon=True).start()

def init_db():
    try:
        cursor.execute('''CREATE TABLE IF NOT EXISTS customers (
            customer_id SERIAL PRIMARY KEY,
            name TEXT, mobile TEXT UNIQUE, address TEXT, dob DATE
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS powers (
            power_id SERIAL PRIMARY KEY,
            customer TEXT, mobile TEXT,
            r_sph TEXT, r_cyl TEXT, r_axis TEXT,
            l_sph TEXT, l_cyl TEXT, l_axis TEXT,
            addition TEXT, notes TEXT
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS bills (
            bill_no SERIAL PRIMARY KEY,
            date TIMESTAMP, customer TEXT, mobile TEXT, address TEXT, dob DATE,
            item TEXT, power_id INTEGER, qty INTEGER, 
            total REAL, paid REAL, balance REAL, payment_mode TEXT,
            total_cost REAL DEFAULT 0,
            status TEXT DEFAULT 'Pending',
            delivery_date DATE
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS inventory (
            inv_id SERIAL PRIMARY KEY,
            type TEXT, name TEXT, brand TEXT, qty INTEGER, 
            price REAL, cost_price REAL DEFAULT 0
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS expenses (
            id SERIAL PRIMARY KEY,
            date DATE, category TEXT, amount REAL, note TEXT
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS pdf_layout (
            key TEXT PRIMARY KEY, value TEXT
        )''')
        conn.commit()
        
        defaults = {
            'shop_name': 'The Eye Plus Optical Shop',
            'shop_address': 'Lanka, Varanasi, Uttar Pradesh',
            'shop_contact': '9876543210',
            'shop_email': 'eyeplus@gmail.com',
            'shop_gstin': '',
            'shop_terms': '1. Goods once sold will not be taken back.\n2. Warranty as per company rules.\n3. Subject to local jurisdiction.',
            'bank_details': 'UPI: 9876543210@ybl'
        }
        
        for k, v in defaults.items():
            cursor.execute("INSERT INTO settings (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING", (k, v))
            
        pdf_defs = {"show_rx": "1", "show_gst": "1", "rx_y_position": "250", "bill_font_size": "9"}
        for k, v in pdf_defs.items():
            cursor.execute("INSERT INTO pdf_layout (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING", (k, v))
            
        conn.commit()
            
    except Exception as e:
        messagebox.showerror("DB Init Error", str(e))

init_db()

# ==========================================
# 🚀 FIXED SMART SEARCH CLASS (Auto-Close & Refresh)
# ==========================================
class SmartSearchEntry(ttk.Entry):
    def __init__(self, parent, search_type="customer", *args, **kwargs):
        super().__init__(parent, *args, **kwargs)
        self.search_type = search_type
        self.var = tk.StringVar()
        self.config(textvariable=self.var)
        self.var.trace('w', self.check_input)
        
        # Popup listbox
        self.lb_frame = tk.Toplevel(parent)
        self.lb_frame.wm_overrideredirect(True)
        self.lb_frame.withdraw()
        self.lb_frame.attributes('-topmost', True) 
        
        self.lb = tk.Listbox(self.lb_frame, width=50, height=5, font=('Arial', 11), bg='#fffbeb', cursor="hand2")
        self.lb.pack(expand=True, fill='both')
        self.lb.bind('<<ListboxSelect>>', self.on_select)
        
        # Bindings
        self.bind("<Down>", self.open_list)
        self.bind("<FocusOut>", self.on_focus_out)  # 👈 FIX: Close on click away
        self.lb.bind("<Return>", self.on_select)
        self.lb.bind("<Escape>", lambda e: self.lb_frame.withdraw())

        self.data_list = [] 
        self.full_map = {} 

    def on_focus_out(self, event):
        # Delay closing to allow listbox click to register
        self.after(200, self.check_focus)

    def check_focus(self):
        # Only close if focus is not on the listbox
        try:
            focused = self.winfo_toplevel().focus_get()
            if focused != self.lb:
                self.lb_frame.withdraw()
        except:
            self.lb_frame.withdraw()

    def open_list(self, event=None):
        if not self.lb_frame.winfo_viewable():
            self.check_input()
        
        self.lb.focus_set()
        
        # FIX: Clear selection so it doesn't auto-select the first item
        self.lb.selection_clear(0, 'end')
        self.lb.activate(0) # Set the "Active" marker to top, ready for next press
        
        return "break" # Prevent double-event firing

    def load_data(self):
        """Fetches data from Cloud DB in background"""
        def fetch():
            try:
                temp_conn = psycopg2.connect(DB_URI)
                temp_cur = temp_conn.cursor()
                
                self.data_list = []
                self.full_map = {}

                if self.search_type == "customer":
                    # 👈 FIX: Sort by ID DESC so newest customers appear first/are loaded
                    temp_cur.execute("SELECT name, mobile, address FROM customers ORDER BY customer_id DESC")
                    for r in temp_cur.fetchall():
                        display_text = f"{r[0]} | {r[1]}" 
                        self.data_list.append(display_text)
                        self.full_map[display_text] = r 

                elif self.search_type == "item":
                    temp_cur.execute("SELECT name, price FROM inventory WHERE qty > 0 ORDER BY name ASC")
                    for r in temp_cur.fetchall():
                        display_text = f"{r[0]}" 
                        self.data_list.append(display_text)
                        self.full_map[display_text] = r

                temp_conn.close()
            except Exception as e:
                print("Search Load Error:", e)

        threading.Thread(target=fetch, daemon=True).start()

    def check_input(self, *args):
        typed = self.var.get()
        if len(typed) < 2: 
            self.lb_frame.withdraw()
            return

        matches = [x for x in self.data_list if typed.lower() in x.lower()][:8]
        
        if matches:
            self.update_listbox(matches)
        else:
            self.lb_frame.withdraw()

    def update_listbox(self, matches):
        self.lb.delete(0, 'end')
        for m in matches: self.lb.insert('end', m)
        
        try:
            x = self.winfo_rootx()
            y = self.winfo_rooty() + self.winfo_height()
            w = self.winfo_width()
            self.lb_frame.geometry(f"{w}x150+{x}+{y}")
            self.lb_frame.deiconify()
            self.lb_frame.lift()
        except: pass

    def on_select(self, event=None):
        if not self.lb.curselection(): return

        text = self.lb.get(self.lb.curselection())
        data = self.full_map.get(text)
        
        if not data: return

        if self.search_type == "customer":
            name, mobile, address = data
            self.delete(0, 'end')
            self.insert(0, mobile)

            if 'ent_cust_name' in globals():
                ent_cust_name.delete(0, 'end')
                ent_cust_name.insert(0, name)
            if 'ent_cust_addr' in globals():
                ent_cust_addr.delete(0, 'end')
                ent_cust_addr.insert(0, address or "")
            ent_cust_name.focus()

        elif self.search_type == "item":
            name, price = data
            self.delete(0, 'end')
            self.insert(0, name)
            
            if 'ent_rate' in globals():
                ent_rate.delete(0, 'end')
                ent_rate.insert(0, price)
            
            if 'ent_qty' in globals():
                ent_qty.focus()

        self.lb_frame.withdraw()

# ---------------- HELPER FUNCTIONS ----------------
def hash_pass(password):
    return hashlib.sha256(password.encode()).hexdigest()
# --- NEW HELPER: Fetch Manual Prescriptions from 'powers' table ---
def get_manual_rx_history(mobile):
    # Select data from the manual 'powers' table
    cursor.execute("""
        SELECT power_id, customer, r_sph, r_cyl, r_axis, l_sph, l_cyl, l_axis, addition, notes 
        FROM powers 
        WHERE mobile=%s 
        ORDER BY power_id DESC
    """, (mobile,))
    
    manual_list = []
    for r in cursor.fetchall():
        # Map the Database columns to the Lens Popup Dictionary keys
        # Note: We treat 'addition' carefully since you might have stored it as text
        add_val = r[8] if r[8] else ""
        
        rx_data = {
            'patient_ref': r[1],
            're_sph': r[2], 're_cyl': r[3], 're_axis': r[4],
            'le_sph': r[5], 'le_cyl': r[6], 'le_axis': r[7],
            # Use the same addition for both eyes initially
            're_add': add_val, 'le_add': add_val,
            # Defaults for fields not in 'powers' table
            'r_nv_sph': '', 'r_nv_cyl': '', 'r_nv_axis': '',
            'l_nv_sph': '', 'l_nv_cyl': '', 'l_nv_axis': '',
            'pd': '', 
            'lens_type': r[9] # Using 'notes' as lens type/description
        }
        
        manual_list.append({
            'bill_no': f"Record #{r[0]}",  # Fake Bill No for display
            'bill_date': "Saved Record",    # Label to distinguish from bills
            'item_name': "Manual Prescription",
            'rx': rx_data
        })
    return manual_list

# ==========================================
# FINAL FIXED SEARCH FUNCTIONS
# ==========================================
def suggest_mobile(event=None):
    # Allow FREE typing always
    typed = ent_mobile.get().strip()

    # Ignore control/navigation keys
    if event and event.keysym in (
        'Up', 'Down', 'Left', 'Right',
        'Return', 'Tab', 'Escape'
    ):
        return

    # Do not suggest for short input
    if len(typed) < 3:
        ent_mobile['values'] = ()
        return

    try:
        cursor.execute(
            """
            SELECT DISTINCT mobile
            FROM customers
            WHERE mobile LIKE %s
            ORDER BY mobile
            LIMIT 8
            """,
            (typed + '%',)
        )

        results = [r[0] for r in cursor.fetchall()]

        # IMPORTANT: only update dropdown list
        # DO NOT force selection
        ent_mobile['values'] = results

    except Exception as e:
        ent_mobile['values'] = ()


def suggest_item(event=None):
    # Ignore navigation keys
    if event.keysym in ['Up', 'Down', 'Return', 'Left', 'Right', 'Tab']: 
        return

    typed = cmb_item.get()
    if len(typed) < 2: 
        return

    # 1. SAVE CURSOR POSITION
    cursor_pos = cmb_item.index(tk.INSERT)

    # 2. SEARCH DB
    cursor.execute(
        "SELECT name FROM inventory WHERE name ILIKE %s AND qty > 0 LIMIT 20",
        ('%' + typed + '%',)
    )
    results = [r[0] for r in cursor.fetchall()]
    cmb_item['values'] = results
    
    # 3. OPEN LIST & RESTORE CURSOR
    if results:
        try: 
            cmb_item.event_generate('<Down>')
            cmb_item.focus_set()
            cmb_item.icursor(cursor_pos)
        except: pass

def fill_customer_by_mobile(event=None):
    mob = ent_mobile.get()
    cursor.execute(
        "SELECT name, address FROM customers WHERE mobile=%s",
        (mob,)
    )
    r = cursor.fetchone()
    if r:
        ent_cust_name.delete(0, 'end')
        ent_cust_name.insert(0, r[0])

        ent_cust_addr.delete(0, 'end')
        ent_cust_addr.insert(0, r[1] or "")

# ---------------- DATABASE HELPER (FIXES TIMEOUTS) ----------------
def get_cursor():
    global conn, cursor
    try:
        # Check if connection is still alive
        if conn is None or conn.closed != 0:
            conn = psycopg2.connect(DB_URI)
            cursor = conn.cursor()
    except:
        conn = psycopg2.connect(DB_URI)
        cursor = conn.cursor()
    return cursor

def get_setting(key):
    cur = get_cursor()
    cur.execute("SELECT value FROM settings WHERE key=%s", (key,))
    c = cur.fetchone()
    return c[0] if c else ""

def get_pdf_setting(key, default=""):
    cur = get_cursor()
    cur.execute("SELECT value FROM pdf_layout WHERE key=%s", (key,))
    r = cur.fetchone()
    return r[0] if r else default

def save_pdf_setting(key, value):
    cur = get_cursor()
    cur.execute("INSERT INTO pdf_layout (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (key, str(value)))
    conn.commit()

def save_setting(key, value):
    cur = get_cursor()
    cur.execute("INSERT INTO settings (key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value", (key, value))
    conn.commit()

def open_file(filepath):
    try:
        if sys.platform == 'win32':
            os.startfile(filepath)
        else:
            subprocess.call(('xdg-open', filepath))
    except:
        pass

def send_whatsapp_msg():
    sel = sale_tree.selection()
    if not sel: 
        messagebox.showwarning("Select Bill", "Please select a bill from the list first.")
        return

    item = sale_tree.item(sel[0])
    vals = item['values']
    bill_no = vals[0]
    cust_name = vals[2]
    mobile = str(vals[3])
    total = vals[5]
    
    if len(mobile) == 10:
        mobile = "91" + mobile 
    
    msg = f"Hello {cust_name}, here is your bill #{bill_no} from {get_setting('shop_name')}.\nTotal Amount: Rs {total}.\nThank you for your business!"
    encoded_msg = urllib.parse.quote(msg)
    
    whatsapp_url = f"https://web.whatsapp.com/send?phone={mobile}&text={encoded_msg}"
    webbrowser.open(whatsapp_url)
    
    pdf_path = os.path.join(BILLS_DIR, f"Bill_{bill_no}.pdf")
    if os.path.exists(pdf_path):
        if sys.platform == 'win32':
            subprocess.run(['explorer', '/select,', pdf_path])
        else:
            open_file(BILLS_DIR)
    else:
        messagebox.showinfo("Note", "WhatsApp opened, but PDF file not found locally.")

# ---------------- EDIT & UPDATE FUNCTIONS ----------------
def update_payment_popup():
    sel = sale_tree.selection()
    if not sel: return
    
    item = sale_tree.item(sel[0])
    bill_no = item['values'][0]
    curr_total = float(item['values'][5])
    curr_bal = float(item['values'][6])
    curr_paid = curr_total - curr_bal
    
    win = tk.Toplevel(root)
    win.title(f"Update Payment - Bill #{bill_no}")
    win.geometry("300x250")
    win.config(bg='#e0f2fe')

    tk.Label(win, text=f"Total Amount: {curr_total}", bg='#e0f2fe', font='bold').pack(pady=10)
    tk.Label(win, text=f"Currently Paid: {curr_paid}", bg='#e0f2fe').pack()
    tk.Label(win, text="New Total Paid Amount:", bg='#e0f2fe', font='bold').pack(pady=(20,5))
    
    e_new_paid = ttk.Entry(win, width=15, font=('Arial', 12))
    e_new_paid.insert(0, str(curr_paid))
    e_new_paid.pack()
    
    def save_payment():
        try:
            new_paid = float(e_new_paid.get())
            new_bal = curr_total - new_paid
            cursor.execute("UPDATE bills SET paid=%s, balance=%s WHERE bill_no=%s", (new_paid, new_bal, bill_no))
            conn.commit()
            load_sales_report()
            update_accounting_stats()
            update_dashboard()
            win.destroy()
            messagebox.showinfo("Success", "Payment Updated Successfully!")
        except ValueError:
            messagebox.showerror("Error", "Invalid Amount")

    tk.Button(win, text="Update Payment", command=save_payment, bg='#059669', fg='white', font='bold').pack(pady=20)

def edit_customer_popup():
    sel = sale_tree.selection()
    if not sel: return
    item = sale_tree.item(sel[0])
    bill_no = item['values'][0]
    curr_name = item['values'][2]
    curr_mob = item['values'][3]

    new_name = simpledialog.askstring("Edit", "Customer Name:", initialvalue=curr_name, parent=root)
    new_mob = simpledialog.askstring("Edit", "Mobile Number:", initialvalue=curr_mob, parent=root)
    
    if new_name and new_mob:
        cursor.execute("UPDATE bills SET customer=%s, mobile=%s WHERE bill_no=%s", (new_name, new_mob, bill_no))
        conn.commit()
        load_sales_report()

def reprint_old_bill():
    sel = sale_tree.selection()
    if not sel: return
    bill_no = sale_tree.item(sel[0])['values'][0]
    cursor.execute("SELECT * FROM bills WHERE bill_no=%s", (bill_no,))
    r = cursor.fetchone()
    if r:
        data = {
            'Bill No': r[0], 'Date': r[1], 'Customer': r[2], 'Mobile': r[3],
            'Address': r[4], 'Total': r[9], 'Paid': r[10], 'Balance': r[11],
            'Mode': r[12], 'DelDate': r[15]
        }
        # Pass raw JSON string from DB (r[6])
        generate_bill_pdf(data, r[6])

# ---------------- LENS POPUP LOGIC (UPDATED) ----------------
def open_lens_popup():
    global current_temp_rx

    pop = tk.Toplevel(root)
    pop.title("Lens Details")
    pop.geometry("750x550")
    pop.transient(root)
    pop.grab_set()

    nb_pop = ttk.Notebook(pop)
    nb_pop.pack(fill='both', expand=True, padx=10, pady=10)
    
    tab_lens = tk.Frame(nb_pop, bg='white')
    nb_pop.add(tab_lens, text='  Lens  ')
    
    # --- 1. Patient Name ---
    f_name = tk.Frame(tab_lens, bg='white', pady=5)
    f_name.pack(fill='x', padx=10)
    tk.Label(f_name, text="Patient / Ref Name:", bg='white', font=('Arial', 10, 'bold')).pack(side='left')
    e_patient_ref = ttk.Entry(f_name, width=30, font=('Arial', 10))
    e_patient_ref.pack(side='left', padx=10)
    
    # Auto-fill name from main screen if empty
    if ent_cust_name.get():
        e_patient_ref.insert(0, ent_cust_name.get()) 

    # --- 2. The Classic Layout Frame ---
    frame_spec = tk.LabelFrame(tab_lens, text=" Spectacles Information ", bg='white', padx=10, pady=10, font=('Arial', 10, 'bold'))
    frame_spec.pack(fill='both', expand=True, padx=10, pady=10)

    # Labels: Right / Left
    tk.Label(frame_spec, text="Right", bg='white', font=('Arial', 10, 'bold')).grid(row=0, column=1, padx=5)
    tk.Label(frame_spec, text="Left", bg='white', font=('Arial', 10, 'bold')).grid(row=0, column=5, padx=5)
    
    # Item Name Display
    lbl_item_name = tk.Label(frame_spec, text=cmb_item.get(), bg='#dbeafe', fg='#1e40af', width=25, font=('Arial', 10))
    lbl_item_name.grid(row=0, column=2, columnspan=3, pady=5)

    # Column Headers
    headers = ['SPH', 'CYL', 'AXIS', 'V/N']
    for i, h in enumerate(headers):
        tk.Label(frame_spec, text=h, bg='white', font=('Arial', 9, 'bold')).grid(row=1, column=1+i)
        tk.Label(frame_spec, text=h, bg='white', font=('Arial', 9, 'bold')).grid(row=1, column=5+i)

    # Row Headers
    tk.Label(frame_spec, text="D.V.", bg='white', font=('bold')).grid(row=2, column=0, pady=8)
    tk.Label(frame_spec, text="N.V.", bg='white', font=('bold')).grid(row=3, column=0, pady=8)
    tk.Label(frame_spec, text="Add", bg='white', font=('bold')).grid(row=4, column=0, pady=8)

    # Entry Grid Logic
    vars_map = {} 
    def make_entry(r, c, key):
        e = ttk.Entry(frame_spec, width=7, justify='center', font=('Arial', 10))
        e.grid(row=r, column=c, padx=3, pady=3)
        vars_map[key] = e
        return e
    
    # --- INPUT FIELDS ---
    # Row 2: Distance Vision (DV)
    make_entry(2, 1, 'r_dv_sph'); make_entry(2, 2, 'r_dv_cyl'); make_entry(2, 3, 'r_dv_axis'); make_entry(2, 4, 'r_dv_vn')
    make_entry(2, 5, 'l_dv_sph'); make_entry(2, 6, 'l_dv_cyl'); make_entry(2, 7, 'l_dv_axis'); make_entry(2, 8, 'l_dv_vn')
    
    # Row 3: Near Vision (NV)
    make_entry(3, 1, 'r_nv_sph'); make_entry(3, 2, 'r_nv_cyl'); make_entry(3, 3, 'r_nv_axis'); make_entry(3, 4, 'r_nv_vn')
    make_entry(3, 5, 'l_nv_sph'); make_entry(3, 6, 'l_nv_cyl'); make_entry(3, 7, 'l_nv_axis'); make_entry(3, 8, 'l_nv_vn')
    
    # Row 4: Addition (ADD)
    make_entry(4, 1, 'r_add'); make_entry(4, 5, 'l_add')

    # Footer Inputs
    tk.Label(frame_spec, text="P.D.", bg='white').grid(row=5, column=0, sticky='e', pady=10)
    e_pd = ttk.Entry(frame_spec, width=40)
    e_pd.grid(row=5, column=1, columnspan=4, sticky='w')

    tk.Label(frame_spec, text="Ref By", bg='white').grid(row=6, column=0, sticky='e')
    e_ref = ttk.Entry(frame_spec, width=40)
    e_ref.grid(row=6, column=1, columnspan=4, sticky='w')

    tk.Label(frame_spec, text="Lens Type:", bg='white').grid(row=6, column=5)
    e_ltype = ttk.Entry(frame_spec, width=15)
    e_ltype.grid(row=6, column=6, columnspan=2)

    # === NEW FEATURE: Auto-Fill Helper Function ===
    def fill_form_with_rx(rx_data):
        if not rx_data: return
        
        def set_val(key, val):
            if key in vars_map:
                vars_map[key].delete(0, 'end')
                vars_map[key].insert(0, val if val else "")
        
        # Right Eye
        set_val('r_dv_sph', rx_data.get('re_sph'))
        set_val('r_dv_cyl', rx_data.get('re_cyl'))
        set_val('r_dv_axis', rx_data.get('re_axis'))
        set_val('r_add', rx_data.get('re_add'))
        
        # Left Eye
        set_val('l_dv_sph', rx_data.get('le_sph'))
        set_val('l_dv_cyl', rx_data.get('le_cyl'))
        set_val('l_dv_axis', rx_data.get('le_axis'))
        set_val('l_add', rx_data.get('le_add'))
        
        # Extras
        e_pd.delete(0,'end'); e_pd.insert(0, rx_data.get('pd', ''))
        e_ltype.delete(0,'end'); e_ltype.insert(0, rx_data.get('lens_type', ''))
        
    # === CHECK IF WE ALREADY HAVE DATA (from main screen button) ===
    if current_temp_rx and current_temp_rx.get("_from_selector"):
        fill_form_with_rx(current_temp_rx)

    # === NEW FEATURE: Button Action to Load History Inside Popup ===
    def load_history_internal():
        mob = ent_mobile.get().strip()
        if not mob:
            messagebox.showwarning("Error", "No mobile number on main screen!")
            return
            
        # Get data using the helper functions we made earlier
        bill_rx = get_all_rx_by_mobile(mob)
        manual_rx = get_manual_rx_history(mob)
        full_list = manual_rx + bill_rx
        
        if not full_list:
            messagebox.showinfo("Empty", "No history found for this customer.")
            return
            
        # Show selector, and pass our fill function as the callback
        select_previous_rx(full_list, fill_form_with_rx)

    # --- SAVE FUNCTION ---
    def save_popup_data():
        global current_temp_rx
        
        # Map UI -> Data Structure
        current_temp_rx = {
            'patient_ref': e_patient_ref.get(),
            're_sph': vars_map['r_dv_sph'].get(), 're_cyl': vars_map['r_dv_cyl'].get(), 're_axis': vars_map['r_dv_axis'].get(), 're_add': vars_map['r_add'].get(),
            'le_sph': vars_map['l_dv_sph'].get(), 'le_cyl': vars_map['l_dv_cyl'].get(), 'le_axis': vars_map['l_dv_axis'].get(), 'le_add': vars_map['l_add'].get(),
            'r_nv_sph': vars_map['r_nv_sph'].get(), 'r_nv_cyl': vars_map['r_nv_cyl'].get(), 'r_nv_axis': vars_map['r_nv_axis'].get(),
            'l_nv_sph': vars_map['l_nv_sph'].get(), 'l_nv_cyl': vars_map['l_nv_cyl'].get(), 'l_nv_axis': vars_map['l_nv_axis'].get(),
            'pd': e_pd.get(), 'lens_type': e_ltype.get()
        }
        
        # Description for Bill
        p_str = f"[{e_patient_ref.get()}] "
        if vars_map['r_dv_sph'].get(): p_str += f"RE:{vars_map['r_dv_sph'].get()} "
        if vars_map['l_dv_sph'].get(): p_str += f"LE:{vars_map['l_dv_sph'].get()} "
        
        ent_other_desc.delete(0, 'end')
        ent_other_desc.insert(0, p_str)
        
        pop.destroy()
        add_cart_item() # Auto-add to cart

    # --- BUTTONS ---
    btn_frame = tk.Frame(tab_lens, bg='white')
    btn_frame.pack(fill='x', pady=10)
    
    # 1. NEW BUTTON: Load History
    tk.Button(btn_frame, text="📂 Load From History", command=load_history_internal, bg='#8b5cf6', fg='white', width=18, font=('bold')).pack(side='left', padx=10)

    # 2. Existing Buttons
    tk.Button(btn_frame, text="Save & Add", command=save_popup_data, bg='#16a34a', fg='white', width=12).pack(side='right', padx=10)
    tk.Button(btn_frame, text="Reset", command=lambda: pop.destroy(), bg='#ef4444', fg='white', width=12).pack(side='right', padx=10)

def open_lens_editor_with_data(rx_data, on_save):
    win = tk.Toplevel(root)
    win.title("Edit Lens Prescription")
    win.geometry("760x560")
    win.transient(root)
    win.grab_set()

    frame = tk.LabelFrame(
        win,
        text=" Spectacles Information ",
        padx=10,
        pady=10,
        font=('Arial', 10, 'bold')
    )
    frame.pack(fill='both', expand=True, padx=10, pady=10)

    # ================= TOP INFO =================
    tk.Label(frame, text="Patient / Ref Name").grid(row=0, column=0, sticky='e')
    e_patient = ttk.Entry(frame, width=30)
    e_patient.grid(row=0, column=1, columnspan=3, sticky='w')
    e_patient.insert(0, rx_data.get('patient_ref',''))

    # ================= HEADERS =================
    tk.Label(frame, text="Right", font=('Arial', 10, 'bold')).grid(row=1, column=1, columnspan=4)
    tk.Label(frame, text="Left", font=('Arial', 10, 'bold')).grid(row=1, column=5, columnspan=4)

    headers = ['SPH','CYL','AXIS','V/N']
    for i,h in enumerate(headers):
        tk.Label(frame, text=h).grid(row=2, column=1+i)
        tk.Label(frame, text=h).grid(row=2, column=5+i)

    # ================= ROW LABELS =================
    tk.Label(frame, text="D.V.", font='bold').grid(row=3, column=0)
    tk.Label(frame, text="N.V.", font='bold').grid(row=4, column=0)
    tk.Label(frame, text="Add", font='bold').grid(row=5, column=0)

    def ent(r,c,val=""):
        e = ttk.Entry(frame, width=7, justify='center')
        e.grid(row=r, column=c, padx=3, pady=3)
        e.insert(0, val or "")
        return e

    # ================= DISTANCE VISION =================
    e_r_dv_sph = ent(3,1, rx_data.get('re_sph'))
    e_r_dv_cyl = ent(3,2, rx_data.get('re_cyl'))
    e_r_dv_axis= ent(3,3, rx_data.get('re_axis'))
    ent(3,4)

    e_l_dv_sph = ent(3,5, rx_data.get('le_sph'))
    e_l_dv_cyl = ent(3,6, rx_data.get('le_cyl'))
    e_l_dv_axis= ent(3,7, rx_data.get('le_axis'))
    ent(3,8)

    # ================= NEAR VISION =================
    e_r_nv_sph = ent(4,1, rx_data.get('r_nv_sph'))
    e_r_nv_cyl = ent(4,2, rx_data.get('r_nv_cyl'))
    e_r_nv_axis= ent(4,3, rx_data.get('r_nv_axis'))
    ent(4,4)

    e_l_nv_sph = ent(4,5, rx_data.get('l_nv_sph'))
    e_l_nv_cyl = ent(4,6, rx_data.get('l_nv_cyl'))
    e_l_nv_axis= ent(4,7, rx_data.get('l_nv_axis'))
    ent(4,8)

    # ================= ADD =================
    e_r_add = ent(5,1, rx_data.get('re_add'))
    e_l_add = ent(5,5, rx_data.get('le_add'))

    # ================= FOOTER =================
    tk.Label(frame, text="P.D.").grid(row=6, column=0, sticky='e')
    e_pd = ttk.Entry(frame, width=30)
    e_pd.grid(row=6, column=1, columnspan=4, sticky='w')
    e_pd.insert(0, rx_data.get('pd',''))

    tk.Label(frame, text="Ref By").grid(row=7, column=0, sticky='e')
    e_ref = ttk.Entry(frame, width=30)
    e_ref.grid(row=7, column=1, columnspan=4, sticky='w')
    e_ref.insert(0, rx_data.get('ref_by',''))

    tk.Label(frame, text="Lens Type").grid(row=7, column=5)
    e_lens = ttk.Entry(frame, width=15)
    e_lens.grid(row=7, column=6, columnspan=2)
    e_lens.insert(0, rx_data.get('lens_type',''))

    # ================= SAVE =================
    def save_rx():
        new_rx = {
            'patient_ref': e_patient.get(),

            # DV
            're_sph': e_r_dv_sph.get(),
            're_cyl': e_r_dv_cyl.get(),
            're_axis': e_r_dv_axis.get(),
            'le_sph': e_l_dv_sph.get(),
            'le_cyl': e_l_dv_cyl.get(),
            'le_axis': e_l_dv_axis.get(),

            # NV
            'r_nv_sph': e_r_nv_sph.get(),
            'r_nv_cyl': e_r_nv_cyl.get(),
            'r_nv_axis': e_r_nv_axis.get(),
            'l_nv_sph': e_l_nv_sph.get(),
            'l_nv_cyl': e_l_nv_cyl.get(),
            'l_nv_axis': e_l_nv_axis.get(),

            # ADD
            're_add': e_r_add.get(),
            'le_add': e_l_add.get(),

            # EXTRA
            'pd': e_pd.get(),
            'ref_by': e_ref.get(),
            'lens_type': e_lens.get()
        }

        on_save(new_rx)
        win.destroy()

    btn = tk.Frame(win)
    btn.pack(pady=10)
    tk.Button(btn, text="💾 Save RX", bg='#16a34a', fg='white', command=save_rx, width=12).pack(side='right', padx=10)
    tk.Button(btn, text="Cancel", bg='#ef4444', fg='white', command=win.destroy, width=12).pack(side='right')

# ==========================================
# FIXED ADD ITEM FUNCTION
# ==========================================
def add_cart_item():
    global current_temp_rx, cart_data
    try:
        item = cmb_item.get()
        if not item: return
        
        qty = float(ent_qty.get() or 1)
        rate = float(ent_rate.get() or 0)
        try: discount = float(ent_disc.get() or 0)
        except: discount = 0
        try: gst_percent = float(ent_gst.get() or 0)
        except: gst_percent = 0
            
        base_val = (qty * rate) - discount
        gst_amt = base_val * (gst_percent / 100)
        total = base_val + gst_amt
        desc = ent_other_desc.get()
        
        order_tree.insert('', 'end', values=('', item, desc, int(qty), round(gst_amt,2), round(discount,2), round(total,2)), tags=('row',))
        
        # Save detailed data to list
        cart_data.append({
            "item_name": item, "desc": desc, "qty": int(qty), "rate": rate,
            "disc": discount, "gst_percent": gst_percent, "gst_amt": gst_amt, "total": total,
            "rx": current_temp_rx.copy() if current_temp_rx else None
        })
        
        current_temp_rx = {} # Reset
        recalc_totals()
        
        # ⚠️ FIX IS HERE: Use delete(0, 'end') instead of set('')
        cmb_item.delete(0, 'end') 
        
        ent_qty.delete(0,'end')
        ent_rate.delete(0,'end')
        ent_disc.delete(0, 'end')
        ent_gst.delete(0, 'end'); ent_gst.insert(0, "0")
        ent_other_desc.delete(0, 'end')
        
        cmb_item.focus_set()
        
    except Exception as e:
        messagebox.showerror("Error", str(e))

# ---------------- CHARTING LOGIC ----------------
def draw_dashboard_chart(frame, start_date, end_date):
    for widget in frame.winfo_children():
        widget.destroy()
    
    dates = []
    sales_data = {}
    exp_data = {}
    
    # FETCH SALES
    cursor.execute("SELECT date, total FROM bills")
    for row in cursor.fetchall():
        try:
            raw_date = row[0]
            if isinstance(raw_date, str):
                d = datetime.strptime(raw_date[:10], '%d-%m-%Y').date()
            else:
                d = raw_date.date()

            if start_date <= d <= end_date:
                d_str = d.strftime('%d-%m')
                sales_data[d_str] = sales_data.get(d_str, 0) + float(row[1])
                if d_str not in dates: dates.append(d_str)
        except Exception as e:
            pass

    # FETCH EXPENSES
    cursor.execute("SELECT date, amount FROM expenses")
    for row in cursor.fetchall():
        try:
            raw_date = row[0]
            if isinstance(raw_date, str):
                d = datetime.strptime(raw_date, '%d-%m-%Y').date()
            else:
                d = raw_date.date()

            if start_date <= d <= end_date:
                d_str = d.strftime('%d-%m')
                exp_data[d_str] = exp_data.get(d_str, 0) + float(row[1])
                if d_str not in dates: dates.append(d_str)
        except Exception as e:
            pass
    

# ---------------- PROFESSIONAL A4 PDF GENERATOR (MULTI-POWER + PRO LAYOUT) ----------------
def generate_bill_pdf(data, items_list_raw=None):
    # 1. Parse the Data (Handle JSON or List)
    items_data = []
    if isinstance(items_list_raw, str):
        try: items_data = json.loads(items_list_raw)
        except: items_data = [{"item_name": items_list_raw, "qty": 1, "rate": 0, "total": 0, "rx": None}]
    elif isinstance(items_list_raw, list):
        items_data = items_list_raw

    file_path = os.path.join(BILLS_DIR, f"Bill_{data['Bill No']}.pdf")
    logo_path = os.path.join(APP_PATH, 'logo.png')

    try:
        c = canvas.Canvas(file_path, pagesize=A4)
        width, height = A4 


        # --- HELPER: Draw Centered Text with Length Limit ---
        def draw_cell(canv, txt, x, y, max_len=15):
            if not txt:
                canv.drawCentredString(x, y, "-")
                return
            
            txt = str(txt)
            # Truncate if text is too long to prevent overlapping
            if len(txt) > max_len:
                txt = txt[:max_len]
            
            # ⚠️ IMPORTANT: Use drawCentredString so numbers align correctly
            canv.drawCentredString(x, y, txt)

        # ==========================================
        # 1. HEADER & LOGO (Professional Style)
        # ==========================================
        if os.path.exists(logo_path):
            try: c.drawImage(logo_path, 30, height-90, width=80, height=60, preserveAspectRatio=True, mask='auto')
            except: pass
        
        c.setFont('Helvetica-Bold', 22)
        c.drawCentredString(width/2, height-50, get_setting('shop_name'))
        c.setFont('Helvetica', 10)
        c.drawCentredString(width/2, height-70, get_setting('shop_address'))
        contact = f"Ph: {get_setting('shop_contact')}"
        if get_setting('shop_email'): contact += f" | {get_setting('shop_email')}"
        c.drawCentredString(width/2, height-85, contact)
        if get_setting('shop_gstin'):
            c.setFont('Helvetica-Bold', 9)
            c.drawCentredString(width/2, height-100, f"GSTIN: {get_setting('shop_gstin')}")
        c.line(30, height-110, width-30, height-110) 

        # ==========================================
        # 2. CUSTOMER & INVOICE BOXES
        # ==========================================
        # Customer Box
        c.rect(30, height-195, 260, 80)
        c.setFont('Helvetica-Bold', 10); c.drawString(40, height-125, "CUSTOMER DETAILS")
        c.setFont('Helvetica', 10)
        c.drawString(40, height-145, f"Name: {data['Customer']}")
        c.drawString(40, height-160, f"Mobile: {data['Mobile']}")
        if data.get('Address'): c.drawString(40, height-175, f"Addr: {data['Address'][:35]}")

        # Invoice Box
        c.rect(305, height-195, 260, 80)
        c.setFont('Helvetica-Bold', 10); c.drawString(315, height-125, "INVOICE DETAILS")
        c.setFont('Helvetica', 10)
        c.drawString(315, height-145, f"Bill No: {data['Bill No']}")
        c.drawString(450, height-145, f"Date: {data['Date']}")
        c.drawString(315, height-160, f"Del Date: {data.get('DelDate','')}")
        c.drawString(315, height-175, "Type: Tax Invoice")

        # ==========================================
        # 3. ITEM TABLE
        # ==========================================
        y = height - 225
        # Table Header
        c.setFillColor(colors.lightgrey)
        c.rect(30, y, width-60, 20, fill=1)
        c.setFillColor(colors.black)
        c.setFont('Helvetica-Bold', 9)
        headers = ["SN", "PARTICULARS / ITEM", "QTY", "RATE", "DISC", "GST", "TOTAL"]
        x_pos = [40, 70, 300, 340, 390, 440, 500]
        for i, h in enumerate(headers): c.drawString(x_pos[i], y+6, h)
        
        y -= 20
        c.line(30, y+20, width-30, y+20) 
        
        c.setFont('Helvetica', 9)
        rx_list = [] # Store prescriptions to print later

        for idx, item in enumerate(items_data):
            # Parse Item Data
            if isinstance(item, dict):
                i_name = item.get('item_name', '')
                i_qty = item.get('qty', 0)
                i_rate = item.get('rate', 0)
                i_disc = item.get('disc', 0)
                i_gst = item.get('gst_amt', 0)
                i_total = item.get('total', 0)
                if item.get('rx'): rx_list.append(item['rx']) # Save Rx for later
            else:
                # Fallback
                i_name = str(item); i_qty=0; i_rate=0; i_disc=0; i_gst=0; i_total=0

            c.drawString(40, y-10, str(idx+1))
            c.drawString(70, y-10, i_name) 
            c.drawString(300, y-10, str(i_qty))
            c.drawString(340, y-10, f"{i_rate:.2f}")
            c.drawString(390, y-10, f"{i_disc:.2f}")
            c.drawString(440, y-10, f"{i_gst:.2f}")
            c.drawString(500, y-10, f"{i_total:.2f}")
            
            y -= 20
            # Page Break Check
            if y < 100:
                c.showPage()
                y = 800
        
        c.line(30, y, width-30, y)

        # --- FINANCIAL SUMMARY ---
        y_fin = y - 20
        c.setFont('Helvetica-Bold', 10)
        c.drawRightString(550, y_fin, f"Grand Total: Rs {data['Total']:.2f}"); y_fin -= 15
        c.drawRightString(550, y_fin, f"Paid: Rs {data['Paid']:.2f}"); y_fin -= 15
        c.drawRightString(550, y_fin, f"Balance: Rs {data['Balance']:.2f}")
        
        y = y_fin - 30 # Move Y down for Rx section

        # ==============================================================================
        # 4. PROFESSIONAL PRESCRIPTION GRIDS (Loop through ALL Patients)
        # ==============================================================================
        if rx_list and get_pdf_setting("show_rx", "1") == "1":
            
            # Title
            c.setFont('Helvetica-Bold', 11)
            c.drawString(30, y, "PRESCRIPTION DETAILS (Rx)")
            y -= 15

            # LOOP through every prescription found in the cart
            for rx in rx_list:
                # Check space
                if y < 120: 
                    c.showPage()
                    y = 750
                
                # --- DRAW THE GRID FOR ONE PERSON ---
                # 1. Patient Name Header
                c.setFillColor(colors.lightgrey)
                c.rect(30, y-20, 520, 20, fill=1, stroke=1)
                c.setFillColor(colors.black)
                c.setFont('Helvetica-Bold', 10)
                pat_name = rx.get('patient_ref', 'Customer')
                c.drawString(40, y-14, f"Rx For: {pat_name}")
                
                y_base = y - 40 # Top of the grid rows

                # 2. Grid Header (SPH, CYL...)
                c.setFont('Helvetica-Bold', 9)
                c.drawString(40, y_base, "EYE"); c.drawString(100, y_base, "SPH"); c.drawString(160, y_base, "CYL")
                c.drawString(220, y_base, "AXIS"); c.drawString(280, y_base, "ADD"); c.drawString(340, y_base, "PD")
                c.line(30, y_base-5, 550, y_base-5)

                # 3. Data Rows
                y_row = y_base - 20
                c.setFont('Helvetica', 9)
                
                # Right Eye
                c.drawString(40, y_row, "RIGHT"); 
                draw_cell(c, rx.get('re_sph'), 110, y_row)
                draw_cell(c, rx.get('re_cyl'), 170, y_row)
                draw_cell(c, rx.get('re_axis'), 230, y_row)
                draw_cell(c, rx.get('re_add'), 290, y_row)
                draw_cell(c, rx.get('pd'), 350, y_row)
                
                # Left Eye
                y_row -= 20
                c.drawString(40, y_row, "LEFT"); 
                draw_cell(c, rx.get('le_sph'), 110, y_row)
                draw_cell(c, rx.get('le_cyl'), 170, y_row)
                draw_cell(c, rx.get('le_axis'), 230, y_row)
                draw_cell(c, rx.get('le_add'), 290, y_row)
                
                # Box around this specific grid
                grid_height = 85
                c.rect(30, y-grid_height, 520, grid_height)
                
                # Move Y down for next person
                y -= (grid_height + 20)

        # ==========================================
        # 5. FOOTER & TERMS
        # ==========================================
        # Ensure footer is at bottom, even if list was long
        c.setFont('Helvetica-Bold', 10); c.drawString(30, 80, "Terms & Conditions:")
        c.setFont('Helvetica', 8)
        terms = get_setting('shop_terms').split('\n')
        term_y = 65
        for line in terms: c.drawString(30, term_y, line); term_y -= 10
        
        c.setFont('Helvetica-Bold', 9); c.drawString(300, 80, "Bank / UPI:")
        c.setFont('Helvetica', 9); c.drawString(300, 65, get_setting('bank_details'))
        
        c.drawRightString(width-30, 40, "Authorized Signatory")
        c.line(width-130, 55, width-30, 55)

        c.save()
        open_file(file_path)
    except Exception as e:
        messagebox.showerror("PDF Error", str(e))

def generate_financial_pdf():
    d_s = ent_date_start.get()
    d_e = ent_date_end.get()
    f_path = os.path.join(REPORTS_DIR, f"Report_{d_s}_to_{d_e}.pdf")
    try:
        start_date = datetime.strptime(d_s, '%d-%m-%Y').date()
        end_date = datetime.strptime(d_e, '%d-%m-%Y').date()
    except:
        messagebox.showerror("Error", "Invalid Date")
        return

    cash_in = 0; upi_in = 0; bank_in = 0; total_sales = 0; total_cogs = 0; total_exp = 0
    
    cursor.execute("SELECT date, paid, payment_mode, total, total_cost FROM bills")
    for r in cursor.fetchall():
        try:
            if start_date <= datetime.strptime(r[0][:10], '%d-%m-%Y').date() <= end_date:
                mode = r[2]
                if mode=='Cash': cash_in += r[1]
                elif mode=='UPI': upi_in += r[1]
                elif mode=='Bank': bank_in += r[1]
                total_sales += r[3]
                total_cogs += r[4] if r[4] else 0
        except: pass
            
    cursor.execute("SELECT date, amount FROM expenses")
    for r in cursor.fetchall():
        try:
            if start_date <= datetime.strptime(r[0], '%d-%m-%Y').date() <= end_date:
                total_exp += r[1]
        except: pass
            
    net = (total_sales - total_cogs) - total_exp
    c = canvas.Canvas(f_path, pagesize=A4)
    w,h = A4
    c.setFont('Helvetica-Bold',14)
    c.drawCentredString(w/2, h-30, get_setting('shop_name'))
    c.setFont('Helvetica',10)
    c.drawCentredString(w/2, h-50, f"Statement: {d_s} to {d_e}")
    y = h-80
    c.setFont('Helvetica-Bold',12); c.drawString(30,y,"Collections"); y-=20
    c.setFont('Helvetica',10)
    c.drawString(30,y,"Cash:"); c.drawRightString(w-30,y,f"{cash_in:.2f}"); y-=15
    c.drawString(30,y,"UPI:"); c.drawRightString(w-30,y,f"{upi_in:.2f}"); y-=15
    c.drawString(30,y,"Bank:"); c.drawRightString(w-30,y,f"{bank_in:.2f}"); y-=25
    c.line(30,y,w-30,y); y-=20
    c.setFont('Helvetica-Bold',12); c.drawString(30,y,"Profit & Loss"); y-=20
    c.setFont('Helvetica',10)
    c.drawString(30,y,"Total Sales:"); c.drawRightString(w-30,y,f"{total_sales:.2f}"); y-=15
    c.drawString(30,y,"Cost of Goods:"); c.drawRightString(w-30,y,f"- {total_cogs:.2f}"); y-=15
    c.drawString(30,y,"Expenses:"); c.drawRightString(w-30,y,f"- {total_exp:.2f}"); y-=25
    c.setFont('Helvetica-Bold',14); c.drawString(30,y,"NET PROFIT:"); c.drawRightString(w-30,y,f"{net:.2f}")
    c.save()
    open_file(f_path)

# ---------------- APP LOGIC ----------------
def update_inventory_list():
    items = []
    try:
        cur = conn.cursor() # FIX
        cur.execute("SELECT name FROM inventory WHERE qty > 0 ORDER BY name ASC")
        for row in cur.fetchall():
            items.append(row[0])
        cmb_item['values'] = items
        cur.close() # FIX
    except:
        pass

def on_item_select(event):
    name = cmb_item.get()
    cursor.execute("SELECT price FROM inventory WHERE name=%s", (name,))
    r = cursor.fetchone()
    if r:
        ent_rate.delete(0, 'end')
        ent_rate.insert(0, r[0])
        ent_qty.focus_set()

def update_balance(e=None):
    try:
        t = float(ent_total.get() or 0)
        p = float(ent_paid.get() or 0)
        ent_balance.config(state='normal')
        ent_balance.delete(0,'end')
        ent_balance.insert(0, round(t-p, 2))
        ent_balance.config(state='readonly')
    except:
        pass

def recalc_totals():
    total = sum(float(order_tree.item(r, 'values')[6]) for r in order_tree.get_children())
    ent_total.delete(0, 'end')
    ent_total.insert(0, round(total, 2))
    update_balance()

def remove_cart_item(event=None):
    global cart_data
    for sel in order_tree.selection():
        idx = order_tree.index(sel)
        order_tree.delete(sel)
        if idx < len(cart_data):
            del cart_data[idx]
    recalc_totals()

# ==========================================
# FIXED RESET FUNCTION (Clears Everything)
# ==========================================
def reset_new_bill_screen():
    global current_temp_rx, cart_data

    # 1. Clear Customer Fields
    # Use .delete(0, 'end') because SmartSearchEntry is an Entry widget
    ent_mobile.delete(0, 'end')  
    ent_cust_name.delete(0, 'end')
    ent_cust_addr.delete(0, 'end')
    ent_cust_dob.delete(0, 'end')

    # 2. Clear Item Fields
    cmb_item.delete(0, 'end')
    ent_qty.delete(0, 'end')
    ent_rate.delete(0, 'end')
    ent_disc.delete(0, 'end')
    ent_gst.delete(0, 'end')
    ent_gst.insert(0, "0")
    ent_other_desc.delete(0, 'end')

    # 3. Clear Cart Treeview
    for r in order_tree.get_children():
        order_tree.delete(r)

    # 4. Clear Totals
    ent_total.delete(0, 'end')
    ent_paid.delete(0, 'end')
    ent_balance.config(state='normal')
    ent_balance.delete(0, 'end')
    ent_balance.config(state='readonly')

    # 5. Reset Variables
    cart_data.clear()
    current_temp_rx = {}

    # 6. Reset Delivery Date to Default (Today + 2 Days)
    ent_del_date.delete(0, 'end')
    ent_del_date.insert(0, (datetime.now() + timedelta(days=2)).strftime('%d-%m-%Y'))

    # 7. Set Focus back to start
    ent_mobile.focus_set()

# --- REWRITTEN ADD_SALE FOR CLOUD ---
def add_sale():
    global cart_data
    try:
        if not cart_data:
            messagebox.showerror('Error', 'No items in cart')
            return
        
        cur = get_cursor()
        
        total_sale_amt = sum(item['total'] for item in cart_data)
        paid = float(ent_paid.get() or 0)
        balance = total_sale_amt - paid
        cust = ent_cust_name.get()
        mob = ent_mobile.get()
        addr = ent_cust_addr.get()
        dob = ent_dob.get() if hasattr(root, 'ent_dob') else ""
        
        if not cust or not mob:
            messagebox.showerror("Error", "Customer Name & Mobile are required")
            return

        # 1. Update/Add Customer
        cur.execute("INSERT INTO customers (name, mobile, address, dob) VALUES (%s, %s, %s, %s) ON CONFLICT (mobile) DO UPDATE SET name=EXCLUDED.name, address=EXCLUDED.address", (cust, mob, addr, dob))

        # 2. Calculate COGS and Deduct Inventory
        total_cost_amt = 0
        for it in cart_data:
            cur.execute("SELECT cost_price FROM inventory WHERE name=%s", (it['item_name'],))
            cp_row = cur.fetchone()
            total_cost_amt += ((cp_row[0] if cp_row else 0) * it['qty'])
            # Stock deduction
            cur.execute("UPDATE inventory SET qty = qty - %s WHERE name=%s", (it['qty'], it['item_name']))

        # 3. Save Bill
        cart_json = json.dumps(cart_data)
        ts = datetime.now().strftime('%d-%m-%Y %H:%M:%S')
        del_date = ent_del_date.get()
        
        cur.execute("""INSERT INTO bills (date, customer, mobile, address, dob, item, total, paid, balance, payment_mode, total_cost, status, delivery_date) 
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING bill_no""", 
                    (ts, cust, mob, addr, dob, cart_json, total_sale_amt, paid, balance, cmb_pay_mode.get(), total_cost_amt, 'Completed', del_date))
        
        bill_no = cur.fetchone()[0]
        conn.commit()
        
        # 4. Generate PDF
        pdf_data = {
            'Bill No': bill_no, 'Date': ts, 'Customer': cust, 'Mobile': mob,
            'Address': addr, 'Total': total_sale_amt, 'Paid': paid, 
            'Balance': balance, 'DelDate': del_date
        }
        generate_bill_pdf(pdf_data, cart_data)
        
        # 5. Reset UI
        cart_data.clear()
        for i in order_tree.get_children(): order_tree.delete(i)
        ent_total.delete(0, 'end'); ent_paid.delete(0, 'end'); ent_balance.config(state='normal'); ent_balance.delete(0, 'end'); ent_balance.config(state='readonly')
        messagebox.showinfo("Success", f"Bill #{bill_no} Saved and Printed Successfully!")
        reset_new_bill_screen()
        
    except Exception as e:
        conn.rollback()
        messagebox.showerror("Critical Error", f"Database Error: {str(e)}")


# --- [PASTE HERE: FEATURE 3 FUNCTION START] ---
def show_patient_history():
    sel = sale_tree.selection()
    if not sel: 
        messagebox.showwarning("Select Bill", "Select a customer's bill to view history.")
        return

    item = sale_tree.item(sel[0])
    mobile = item['values'][3] # Get Mobile Number
    cust_name = item['values'][2]

    # Create Popup
    win = tk.Toplevel(root)
    win.title(f"Vision History: {cust_name}")
    win.geometry("600x450")

    # Fetch Data
    dates = []
    r_sph_vals = []
    l_sph_vals = []

    try:
        # Note: This assumes you have 'powers' table data linked to mobile.
        # If you are only saving bills, this might be empty until you start using the 'powers' table.
        cursor.execute("SELECT customer, r_sph, l_sph FROM powers WHERE mobile=%s ORDER BY power_id ASC", (str(mobile),))
        rows = cursor.fetchall()

        # If no direct power table data, try to extract from old bills (advanced)
        if not rows:
            tk.Label(win, text="No history records found in 'Powers' table.", font=('Arial', 12)).pack(pady=20)
            tk.Label(win, text="(History builds up as you save prescriptions)", fg='gray').pack()
            return

        # Dummy date generation for this example (since 'powers' table might not have dates in your specific schema)
        # In a real scenario, you'd select the 'date' column.
        import random
        for idx, r in enumerate(rows):
            try:
                # Attempt to parse float, default to 0 if text
                r_val = float(r[1]) if r[1] and r[1].replace('.','',1).isdigit() else 0
                l_val = float(r[2]) if r[2] and r[2].replace('.','',1).isdigit() else 0

                dates.append(f"Visit {idx+1}") 
                r_sph_vals.append(r_val)
                l_sph_vals.append(l_val)
            except: pass

        if not dates: return

        # Plotting
        fig = Figure(figsize=(5, 4), dpi=100)
        ax = fig.add_subplot(111)

        ax.plot(dates, r_sph_vals, marker='o', label='Right Eye (SPH)', color='blue')
        ax.plot(dates, l_sph_vals, marker='x', label='Left Eye (SPH)', color='red')

        ax.set_title(f"Power Progression: {cust_name}")
        ax.set_ylabel("Diopters (Power)")
        ax.grid(True)
        ax.legend()

        canvas = FigureCanvasTkAgg(fig, master=win)
        canvas.draw()
        canvas.get_tk_widget().pack(fill='both', expand=True)

    except Exception as e:
        messagebox.showerror("Error", str(e))
# --- [FEATURE 3 FUNCTION END] ---
def autofill_power(event=None):
    mob = ent_mobile.get()
    if not mob: return
    cursor.execute('SELECT * FROM powers WHERE mobile=%s ORDER BY power_id DESC', (mob,))
    r = cursor.fetchone()
    if r:
        ent_cust_name.delete(0, 'end')
        ent_cust_name.insert(0, r[1])
        ent_power_id.set(r[0])
        if messagebox.askyesno("Found", "Load Prescription?"):
            ent_other_desc.delete(0, 'end')
            ent_other_desc.insert(0, r[10] if r[10] else "")

def load_sales_report():
    sale_tree.delete(*sale_tree.get_children())
    sale_tree.tag_configure('Pending', foreground='red')
    sale_tree.tag_configure('Ready', foreground='orange')
    sale_tree.tag_configure('Delivered', foreground='green')
    cursor.execute('SELECT bill_no, date, customer, mobile, item, total, balance, status, delivery_date FROM bills ORDER BY bill_no DESC LIMIT 50')
    for r in cursor.fetchall():
        sale_tree.insert('', 'end', values=r, tags=(r[7],))

def update_status_btn():
    sel = sale_tree.selection()
    if not sel: return
    item = sale_tree.item(sel[0])
    b_no = item['values'][0]
    curr = item['values'][7]
    new_stat = 'Ready' if curr == 'Pending' else 'Delivered'
    cursor.execute("UPDATE bills SET status=%s WHERE bill_no=%s", (new_stat, b_no))
    conn.commit()
    load_sales_report()
    update_dashboard()

# --- ACCOUNTING LOGIC ---
def add_expense():
    cat = cmb_exp_cat.get()
    amt = ent_exp_amt.get()
    note = ent_exp_note.get()
    if not amt: return
    cursor.execute("INSERT INTO expenses (date, category, amount, note) VALUES (%s,%s,%s,%s)",
                   (datetime.now().strftime('%d-%m-%Y'), cat, float(amt), note))
    conn.commit()
    ent_exp_amt.delete(0,'end')
    ent_exp_note.delete(0,'end')
    update_accounting_stats()

def on_period_change(event=None):
    mode = cmb_period.get()
    today = datetime.now()
    s = e = ""
    if mode == 'Today':
        s = e = today.strftime('%d-%m-%Y')
    elif mode == 'This Week':
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
        s = start.strftime('%d-%m-%Y')
        e = end.strftime('%d-%m-%Y')
    elif mode == 'This Month':
        s = today.replace(day=1).strftime('%d-%m-%Y')
        next_month = today.replace(day=28) + timedelta(days=4)
        e = (next_month - timedelta(days=next_month.day)).strftime('%d-%m-%Y')
    
    if mode != 'Custom':
        ent_date_start.delete(0, 'end')
        ent_date_start.insert(0, s)
        ent_date_end.delete(0, 'end')
        ent_date_end.insert(0, e)
        update_accounting_stats()

def update_accounting_stats():
    try:
        d_s_str = ent_date_start.get()
        d_e_str = ent_date_end.get()
        start_date = datetime.strptime(d_s_str, '%d-%m-%Y').date()
        end_date = datetime.strptime(d_e_str, '%d-%m-%Y').date()
    except:
        return

    total_sales = 0
    total_cogs = 0
    total_exp = 0
    cash_in = 0
    upi_in = 0
    bank_in = 0

    cursor.execute("SELECT date, total, total_cost, paid, payment_mode FROM bills")
    for r in cursor.fetchall():
        try:
            if start_date <= datetime.strptime(r[0][:10], '%d-%m-%Y').date() <= end_date:
                total_sales += r[1]
                total_cogs += r[2] if r[2] else 0
                mode = r[4]
                if mode == 'Cash': cash_in += r[3]
                elif mode == 'UPI': upi_in += r[3]
                elif mode == 'Bank': bank_in += r[3]
        except:
            pass

    cursor.execute("SELECT date, amount FROM expenses")
    for r in cursor.fetchall():
        try:
            if start_date <= datetime.strptime(r[0], '%d-%m-%Y').date() <= end_date:
                total_exp += r[1]
        except:
            pass

    lbl_stat_sales.config(text=f"Rs {total_sales:.2f}")
    lbl_stat_profit.config(text=f"Rs {total_sales - total_cogs - total_exp:.2f}")
    lbl_stat_exp.config(text=f"Rs {total_exp:.2f}")
    lbl_mode_cash.config(text=f"Cash: Rs {cash_in:.2f}")
    lbl_mode_upi.config(text=f"UPI: Rs {upi_in:.2f}")
    lbl_mode_bank.config(text=f"Bank: Rs {bank_in:.2f}")
    
    try:
        draw_dashboard_chart(chart_frame, start_date, end_date)
    except:
        pass
# ================= PRESCRIPTION DATA LOADER =================
def load_prescriptions(search=""):
    rx_tree.delete(*rx_tree.get_children())

    q = f"%{search}%"
    cursor.execute("""
        SELECT power_id, customer, mobile,
               r_sph, r_cyl, r_axis,
               l_sph, l_cyl, l_axis,
               addition, notes
        FROM powers
        WHERE customer ILIKE %s OR mobile ILIKE %s
        ORDER BY power_id DESC
    """, (q, q))

    for r in cursor.fetchall():
        rx_tree.insert('', 'end', values=r)
# ================= END PRESCRIPTION DATA LOADER =================
# ================= FULL RX EDITOR (LENS FORMAT) =================
def open_rx_editor(power_id):
    cursor.execute("""
        SELECT customer, mobile,
               r_sph, r_cyl, r_axis,
               l_sph, l_cyl, l_axis,
               addition, notes
        FROM powers
        WHERE power_id=%s
    """, (power_id,))
    rx = cursor.fetchone()

    if not rx:
        messagebox.showerror("Error", "Prescription not found")
        return

    win = tk.Toplevel(root)
    win.title(f"Edit Prescription - {rx[0]}")
    win.geometry("760x520")
    win.transient(root)
    win.grab_set()

    # ---------------- UI FRAME ----------------
    frame = tk.LabelFrame(
        win,
        text=" Spectacles Information ",
        padx=10,
        pady=10,
        font=('Arial', 10, 'bold')
    )
    frame.pack(fill='both', expand=True, padx=10, pady=10)

    # Headers
    tk.Label(frame, text="Right", font=('Arial', 10, 'bold')).grid(row=0, column=1, columnspan=4)
    tk.Label(frame, text="Left", font=('Arial', 10, 'bold')).grid(row=0, column=5, columnspan=4)

    headers = ['SPH', 'CYL', 'AXIS', 'V/N']
    for i, h in enumerate(headers):
        tk.Label(frame, text=h).grid(row=1, column=1+i)
        tk.Label(frame, text=h).grid(row=1, column=5+i)

    # Row labels
    tk.Label(frame, text="D.V.", font='bold').grid(row=2, column=0)
    tk.Label(frame, text="N.V.", font='bold').grid(row=3, column=0)
    tk.Label(frame, text="Add", font='bold').grid(row=4, column=0)

    def ent(r,c,val=""):
        e = ttk.Entry(frame, width=7, justify='center')
        e.grid(row=r, column=c, padx=3, pady=3)
        e.insert(0, val or "")
        return e

    # ===== EXISTING VALUES MAP =====
    r_sph, r_cyl, r_axis = rx[2], rx[3], rx[4]
    l_sph, l_cyl, l_axis = rx[5], rx[6], rx[7]
    r_add = rx[8]
    l_add = rx[8]   # 👈 until DB split (explained below)

    # DV
    e_r_dv_sph = ent(2,1,r_sph); e_r_dv_cyl = ent(2,2,r_cyl); e_r_dv_axis = ent(2,3,r_axis); ent(2,4)
    e_l_dv_sph = ent(2,5,l_sph); e_l_dv_cyl = ent(2,6,l_cyl); e_l_dv_axis = ent(2,7,l_axis); ent(2,8)

    # NV (editable but optional)
    e_r_nv_sph = ent(3,1); e_r_nv_cyl = ent(3,2); e_r_nv_axis = ent(3,3); ent(3,4)
    e_l_nv_sph = ent(3,5); e_l_nv_cyl = ent(3,6); e_l_nv_axis = ent(3,7); ent(3,8)

    # ADD (SEPARATE)
    e_r_add = ent(4,1,r_add)
    e_l_add = ent(4,5,l_add)

    # Footer
    tk.Label(frame, text="P.D.").grid(row=5, column=0, sticky='e')
    e_pd = ttk.Entry(frame, width=40)
    e_pd.grid(row=5, column=1, columnspan=4, sticky='w')

    tk.Label(frame, text="Lens Type").grid(row=6, column=5)
    e_lens = ttk.Entry(frame, width=15)
    e_lens.grid(row=6, column=6, columnspan=2)
    e_lens.insert(0, rx[9] or "")

    # ---------------- SAVE ----------------
    def save_rx():
        cursor.execute("""
            UPDATE powers SET
                r_sph=%s, r_cyl=%s, r_axis=%s,
                l_sph=%s, l_cyl=%s, l_axis=%s,
                addition=%s,
                notes=%s
            WHERE power_id=%s
        """, (
            e_r_dv_sph.get(), e_r_dv_cyl.get(), e_r_dv_axis.get(),
            e_l_dv_sph.get(), e_l_dv_cyl.get(), e_l_dv_axis.get(),
            f"R:{e_r_add.get()} | L:{e_l_add.get()}",
            e_lens.get(),
            power_id
        ))
        conn.commit()
        load_prescriptions()
        win.destroy()
        messagebox.showinfo("Saved", "Prescription updated successfully")

    btn = tk.Frame(win)
    btn.pack(fill='x', pady=10)
    tk.Button(btn, text="💾 Save", bg='#16a34a', fg='white', command=save_rx, width=12).pack(side='right', padx=10)
    tk.Button(btn, text="Cancel", bg='#ef4444', fg='white', command=win.destroy, width=12).pack(side='right')
# ================= END FULL RX EDITOR =================

# ================= RX EDIT FROM HISTORY =================
def edit_rx_from_history():
    sel = sale_tree.selection()
    if not sel:
        messagebox.showwarning("Select Bill", "Please select a bill first.")
        return

    mobile = sale_tree.item(sel[0])['values'][3]

    cursor.execute("""
        SELECT power_id
        FROM powers
        WHERE mobile=%s
        ORDER BY power_id DESC
        LIMIT 1
    """, (str(mobile),))

    r = cursor.fetchone()
    if not r:
        messagebox.showinfo("No Prescription", "No prescription found for this customer.")
        return

    open_rx_editor(r[0])
# ================= END RX EDIT FROM HISTORY =================
# ========= BILL ITEM RX HELPERS =========
def get_bill_items(bill_no):
    cursor.execute("SELECT item FROM bills WHERE bill_no=%s", (bill_no,))
    r = cursor.fetchone()
    return json.loads(r[0]) if r else []

def get_all_rx_by_mobile(mobile):
    cursor.execute(
        """
        SELECT bill_no, date, item
        FROM bills
        WHERE mobile=%s AND item IS NOT NULL
        ORDER BY bill_no DESC
        LIMIT 20
        """,
        (mobile,)
    )

    rx_list = []

    for bill_no, bill_date, item_json in cursor.fetchall():
        try:
            items = json.loads(item_json)
            for it in items:
                if it.get('rx'):
                    rx_list.append({
                        'bill_no': bill_no,
                        'bill_date': bill_date.strftime('%d-%m-%Y'),
                        'rx': it['rx'],
                        'item_name': it.get('item_name', '')
                    })
        except:
            pass

    return rx_list

def select_previous_rx(rx_list, on_select):
    win = tk.Toplevel(root)
    win.title("Select Previous Prescription")
    win.geometry("520x380")
    win.transient(root)
    win.grab_set()

    lb = tk.Listbox(win, font=('Arial', 10), height=12)
    lb.pack(fill='both', expand=True, padx=10, pady=10)

    for r in rx_list:
        rx = r['rx']
        summary = (
            f"{r['bill_date']} | "
            f"{r.get('item_name','Lens')} | "
            f"{rx.get('patient_ref','')} | "
            f"RE {rx.get('re_sph','')} | "
            f"LE {rx.get('le_sph','')} | "
            f"ADD {rx.get('re_add','')}"
        )
        lb.insert('end', summary)


    def use_selected():
        sel = lb.curselection()
        if not sel:
            messagebox.showwarning("Select RX", "Please select a prescription")
            return
        rx = rx_list[sel[0]]['rx']
        rx["_from_selector"] = True
        on_select(rx)  
        win.destroy()

    btn = tk.Frame(win)
    btn.pack(pady=10)

    tk.Button(btn, text="Use Selected RX", bg='#16a34a', fg='white',
              width=16, command=use_selected).pack(side='left', padx=5)

    tk.Button(btn, text="Create New RX", bg='#2563eb', fg='white',
              width=16, command=lambda: (on_select(None), win.destroy())).pack(side='left', padx=5)

def open_lens_rx_selector():
    # 1. Validation: Ensure Mobile is entered
    mob = ent_mobile.get().strip()
    if not mob:
        messagebox.showwarning("Mobile Required", "Please enter customer mobile number first")
        return

    # 2. Clear any old temporary data so the form opens CLEAN/BLANK
    global current_temp_rx
    current_temp_rx = {} 
    
    # 3. DIRECTLY Open the Lens Form (Don't check history yet)
    open_lens_popup()

def get_last_rx_by_mobile(mobile):
    cursor.execute(
        """
        SELECT item FROM bills
        WHERE mobile=%s AND item IS NOT NULL
        ORDER BY bill_no DESC
        LIMIT 1
        """,
        (mobile,)
    )
    r = cursor.fetchone()
    if not r:
        return None

    try:
        items = json.loads(r[0])
        for it in items:
            if it.get('rx'):
                return it['rx']
    except:
        return None

    return None


def save_bill_items(bill_no, items):
    cursor.execute(
        "UPDATE bills SET item=%s WHERE bill_no=%s",
        (json.dumps(items), bill_no)
    )
    conn.commit()
# ========= END HELPERS =========
def choose_rx_item_from_bill():
    sel = sale_tree.selection()
    if not sel:
        messagebox.showwarning("Select Bill", "Select a bill first")
        return

    bill_no = sale_tree.item(sel[0])['values'][0]
    items = get_bill_items(bill_no)

    rx_items = [(i, it) for i, it in enumerate(items) if it.get('rx')]
    if not rx_items:
        messagebox.showinfo("No RX", "No prescription items in this bill")
        return

    win = tk.Toplevel(root)
    win.title(f"Bill #{bill_no} - Lens Prescriptions")
    win.geometry("400x300")

    lb = tk.Listbox(win, font=('Arial', 11))
    lb.pack(fill='both', expand=True, padx=10, pady=10)

    for idx, it in rx_items:
        lb.insert('end', f"{it['item_name']}")

    def edit_selected():
        s = lb.curselection()
        if not s:
            return
        open_rx_editor_for_item(bill_no, rx_items[s[0]][0])
        win.destroy()

    tk.Button(win, text="✏️ Edit Selected Lens", command=edit_selected,
              bg='#f59e0b', fg='black').pack(pady=10)

def open_rx_editor_for_item(bill_no, item_index):
    items = get_bill_items(bill_no)
    rx_data = items[item_index]['rx']

    open_lens_editor_with_data(
        rx_data,
        on_save=lambda new_rx: save_rx_for_item(bill_no, item_index, new_rx)
    )

def save_rx_for_item(bill_no, idx, new_rx):
    items = get_bill_items(bill_no)
    items[idx]['rx'] = new_rx
    save_bill_items(bill_no, items)
    messagebox.showinfo("Saved", "Prescription updated for selected lens")

# ---------------- GUI SETUP ----------------
# ==========================================
# 🔒 FEATURE: MODERN SECURE LOGIN (FINAL)
# ==========================================
def login_screen():
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS users (username TEXT PRIMARY KEY, password TEXT, role TEXT)")
        cursor.execute("SELECT count(*) FROM users")
        if cursor.fetchone()[0] == 0:
            cursor.execute(
    "INSERT INTO users VALUES (%s, %s, %s)",
    ('admin', hash_pass('admin123'), 'Owner')
)

            conn.commit()
    except Exception as e:
        messagebox.showerror("Login DB Error", str(e))
        return

    login_win = tk.Tk()
    login_win.title("Security Check")
    login_win.geometry("450x480")
    
    bg_color = "#f3f4f6" 
    login_win.configure(bg=bg_color)
    login_win.resizable(False, False)
    
    sw = login_win.winfo_screenwidth()
    sh = login_win.winfo_screenheight()
    x = (sw - 450) // 2
    y = (sh - 480) // 2
    login_win.geometry(f"450x480+{x}+{y}")

    def on_close():
        login_win.destroy()
        sys.exit()
    login_win.protocol("WM_DELETE_WINDOW", on_close)

    card = tk.Frame(login_win, bg='white', relief='flat')
    card.place(relx=0.5, rely=0.5, anchor='center', width=380, height=410)

    header_h = 130
    header_canvas = tk.Canvas(card, bg='#1e3a8a', height=header_h, width=380, highlightthickness=0)
    header_canvas.pack(side='top', fill='x')

    color1 = (30, 58, 138)  # Dark Blue
    color2 = (6, 182, 212)  # Cyan
    width = 380
    for i in range(width):
        r = int(color1[0] + (color2[0] - color1[0]) * i / width)
        g = int(color1[1] + (color2[1] - color1[1]) * i / width)
        b = int(color1[2] + (color2[2] - color1[2]) * i / width)
        color = f'#{r:02x}{g:02x}{b:02x}'
        header_canvas.create_line(i, 0, i, header_h, fill=color)

    header_canvas.create_text(190, 50, text="👁", fill='white', font=('Segoe UI', 40))
    header_canvas.create_text(190, 95, text="OPTIXCRAFTER PRO", fill='white', font=('Segoe UI', 16, 'bold'))
    header_canvas.create_text(190, 118, text="Cloud Edition Access", fill='#cffafe', font=('Segoe UI', 10))

    form_frame = tk.Frame(card, bg='white', padx=30, pady=20)
    form_frame.pack(fill='both', expand=True)

    def create_input(parent, placeholder, icon_char, is_pass=False):
        f = tk.Frame(parent, bg='white', borderwidth=0)
        f.pack(fill='x', pady=(0, 15))
        tk.Label(f, text=placeholder, bg='white', fg='#6b7280', font=('Segoe UI', 9)).pack(anchor='w', pady=(0, 2))
        border = tk.Frame(f, bg='#d1d5db', padx=1, pady=1)
        border.pack(fill='x')
        inner = tk.Frame(border, bg='white')
        inner.pack(fill='x')
        tk.Label(inner, text=icon_char, bg='white', fg='gray', font=('Arial', 10), width=3).pack(side='left', pady=8)
        entry = ttk.Entry(inner, font=('Segoe UI', 11))
        if is_pass: entry.config(show="●")
        entry.pack(side='left', fill='x', expand=True, padx=(0, 5))
        return entry

    e_user = create_input(form_frame, "Username", "👤") 
    e_user.insert(0, "admin")
    
    e_pass = create_input(form_frame, "Password", "🔒", is_pass=True) 

    # --- UPDATED ASYNC LOGIN TO PREVENT FREEZING ---
    def verify_login(event=None):
        u = e_user.get()
        p = e_pass.get()
        btn.config(text="Verifying...", state='disabled')

        def background_check():
            try:
                # Use a fresh connection for the thread
                t_conn = psycopg2.connect(DB_URI)
                t_cur = t_conn.cursor()
                t_cur.execute(
    "SELECT * FROM users WHERE username=%s AND password=%s",
    (u, hash_pass(p))
)

                result = t_cur.fetchone()
                t_conn.close()

                if result:
                    # Success: Close window in main thread
                    login_win.after(0, lambda: login_win.destroy())
                else:
                    # Fail: Show error in main thread
                    login_win.after(0, lambda: [messagebox.showerror("Access Denied", "Invalid Username or Password"), btn.config(text="SECURE LOGIN", state='normal')])
            except Exception as e:
                login_win.after(0, lambda: [messagebox.showerror("Error", "Connection Failed"), btn.config(text="SECURE LOGIN", state='normal')])
        
        run_async(background_check)

    btn = tk.Button(form_frame, text="SECURE LOGIN", command=verify_login, 
                    bg='#10b981', fg='white', font=('Segoe UI', 11, 'bold'), 
                    relief='flat', cursor='hand2', pady=8)
    btn.pack(fill='x', pady=(10, 0))

    login_win.bind('<Return>', verify_login)
    login_win.mainloop()

# --- CALL LOGIN BEFORE MAIN APP ---
login_screen()

root = tk.Tk()
style = ttk.Style()
style.theme_use('clam')

# Colors
COL_BG = '#f8fafc' 
COL_HEADER = '#1e3a8a' 
COL_BTN_MAIN = '#2563eb' 
COL_BTN_SEC = '#4b5563' 
COL_ACCENT = '#d97706' 

style.configure('TFrame', background=COL_BG)
style.configure('TLabel', background=COL_BG, font=('Arial', 10))
style.configure('TButton', font=('Arial', 10, 'bold'), borderwidth=1)
style.configure('Treeview', font=('Arial', 10), rowheight=25)
style.configure('Treeview.Heading', font=('Arial', 10, 'bold'), background='#e2e8f0')
style.configure('TLabelframe', background=COL_BG, font=('Arial', 10, 'bold'))
style.configure('TLabelframe.Label', background=COL_BG, foreground=COL_HEADER)

root.title('OptixCrafter Pro v6.0 - CLOUD A4 Edition')
root.geometry('1280x800') 
root.configure(bg=COL_BG)

ent_power_id = tk.IntVar(value=0)

# --- HEADER ---
header = tk.Frame(root, bg=COL_HEADER, height=70)
header.pack(fill='x')
lbl_header = tk.Label(header, text=get_setting('shop_name'), bg=COL_HEADER, fg='white', font=('Segoe UI', 22, 'bold'))
lbl_header.pack(side='left', padx=25, pady=10)
tk.Label(header, text=datetime.now().strftime('%d %b %Y'), bg=COL_HEADER, fg='#bfdbfe', font=('Arial', 12)).pack(side='right', padx=25)

nb = ttk.Notebook(root)
nb.pack(fill='both', expand=True, padx=10, pady=10)

# TAB 0: DASHBOARD
home_tab = tk.Frame(nb, bg=COL_BG)
nb.add(home_tab, text='  Dashboard  ')

# --- TOP STATS SECTION ---
dash_top = tk.Frame(home_tab, bg='#e0f2fe', height=120)
dash_top.pack(fill='x', padx=15, pady=15)

lbl_val_sales = None
lbl_val_pending = None
lbl_val_delivered = None
lbl_birthday_list = None 

def create_stat_box(parent, title, color):
    f = tk.Frame(parent, bg='white', relief='solid', borderwidth=1)
    f.pack(side='left', padx=10, pady=10, fill='both', expand=True)
    tk.Label(f, text=title, bg='white', fg='gray', font=('Arial', 9)).pack(pady=5)
    lbl = tk.Label(f, text="Loading...", bg='white', fg=color, font=('Segoe UI', 16, 'bold'))
    lbl.pack(pady=5)
    return lbl

lbl_val_sales = create_stat_box(dash_top, "TODAY SALES", '#16a34a')
lbl_val_pending = create_stat_box(dash_top, "PENDING ORDERS", '#f59e0b')
lbl_val_delivered = create_stat_box(dash_top, "DELIVERED TODAY", '#2563eb')

# --- MIDDLE SECTION (BUTTONS & BIRTHDAY LIST) ---
mid_section = tk.Frame(home_tab, bg=COL_BG)
mid_section.pack(fill='both', expand=True, padx=15, pady=5)

btn_area = tk.Frame(mid_section, bg=COL_BG)
btn_area.pack(side='left', fill='both', expand=True)

def go_tab(i): nb.select(i)
big_btn = {"font": ('Segoe UI', 12, 'bold'), "width": 18, "height": 2}

tk.Button(btn_area, text="➕ NEW BILL", bg='#16a34a', fg='white', command=lambda: go_tab(1), **big_btn).grid(row=0, column=0, padx=10, pady=10)
tk.Button(btn_area, text="📄 BILL HISTORY", bg='#2563eb', fg='white', command=lambda: go_tab(3), **big_btn).grid(row=0, column=1, padx=10, pady=10)
tk.Button(btn_area, text="📦 INVENTORY", bg='#9333ea', fg='white', command=lambda: go_tab(4), **big_btn).grid(row=1, column=0, padx=10, pady=10)
tk.Button(btn_area, text="📊 ACCOUNTING", bg='#0f766e', fg='white', command=lambda: go_tab(2), **big_btn).grid(row=1, column=1, padx=10, pady=10)

bd_frame = tk.LabelFrame(mid_section, text=" 🎉 Today's Birthdays ", bg='white', font=('Arial', 10, 'bold'), fg='#db2777')
bd_frame.pack(side='right', fill='both', expand=True, padx=(20, 0))

lb_birthdays = tk.Listbox(bd_frame, font=('Arial', 10), borderwidth=0, bg='#fff1f2', activestyle='none')
lb_birthdays.pack(fill='both', expand=True, padx=5, pady=5)

def update_dashboard():
    try:
        today_str = datetime.now().strftime('%d-%m-%Y')

        cursor.execute("SELECT SUM(total) FROM bills WHERE date LIKE %s", (today_str+'%',))
        res = cursor.fetchone()[0]
        sales = res if res else 0
        if lbl_val_sales: lbl_val_sales.config(text=f"Rs {sales:.2f}") # Added safety check

        cursor.execute("SELECT COUNT(*) FROM bills WHERE status='Pending'")
        pending = cursor.fetchone()[0]
        if lbl_val_pending: lbl_val_pending.config(text=str(pending))

        cursor.execute("SELECT COUNT(*) FROM bills WHERE status='Delivered' AND delivery_date=%s", (today_str,))
        delivered = cursor.fetchone()[0]
        if lbl_val_delivered: lbl_val_delivered.config(text=str(delivered))

        lb_birthdays.delete(0, 'end') 
        today_day_month = datetime.now().strftime('%d-%m') 

        cursor.execute("SELECT name, mobile, dob FROM customers WHERE dob LIKE %s", (today_day_month+'%',))
        rows = cursor.fetchall()

        if rows:
            for r in rows:
                lb_birthdays.insert('end', f"🎂 {r[0]} ({r[1]})")
        else:
            lb_birthdays.insert('end', "No birthdays today")

        # --- [PASTE HERE: FEATURE 1 START] ---
        # Remove old alerts first to prevent duplicates
        for widget in dash_top.winfo_children():
            if isinstance(widget, tk.Frame) and getattr(widget, 'is_alert', False):
                widget.destroy()

        # Check for items with Qty < 3
        cursor.execute("SELECT name, qty FROM inventory WHERE qty < 3")
        low_items = cursor.fetchall()

        if low_items:
            # Create a Red Alert Box in the dash_top frame
            f_alert = tk.Frame(dash_top, bg='#fee2e2', borderwidth=1, relief='solid')
            f_alert.is_alert = True # Tag it so we can find it later
            f_alert.pack(fill='x', side='bottom', padx=10, pady=5) # Pack at bottom of stats area

            tk.Label(f_alert, text="⚠️ LOW STOCK ALERT", bg='#fee2e2', fg='#b91c1c', font=('Arial', 10, 'bold')).pack(anchor='w', padx=5, pady=2)

            msg = "Running low on: " + ", ".join([f"{i[0]} ({i[1]})" for i in low_items[:3]])
            if len(low_items) > 3: msg += "..."

            tk.Label(f_alert, text=msg, bg='#fee2e2', fg='#b91c1c', font=('Arial', 9)).pack(anchor='w', padx=5, pady=(0,5))
        # --- [FEATURE 1 END] ---

    except Exception as e:
        print(f"Dash Update Error: {e}")

# TAB 1: NEW BILL
front_tab = tk.Frame(nb, bg=COL_BG)
nb.add(front_tab, text='  New Bill  ')

top_frame = ttk.LabelFrame(front_tab, text="Bill / Customer Details", padding=15)
top_frame.pack(fill='x', padx=10, pady=5)
top_frame.columnconfigure(1, weight=1); top_frame.columnconfigure(3, weight=1); top_frame.columnconfigure(5, weight=1); top_frame.columnconfigure(7, weight=1)

tk.Label(top_frame, text="Bill No (Auto):").grid(row=0, column=0, sticky='e', padx=5)
tk.Entry(top_frame, width=12, state='disabled', font=('Arial', 11)).grid(row=0, column=1, padx=5, sticky='w')
tk.Label(top_frame, text="Date:").grid(row=0, column=2, sticky='e', padx=5)
tk.Label(top_frame, text=datetime.now().strftime('%d-%m-%Y'), font=('Arial', 11, 'bold'), fg=COL_HEADER).grid(row=0, column=3, padx=5, sticky='w')
tk.Label(top_frame, text="Del. Date:").grid(row=0, column=4, sticky='e', padx=5)
ent_del_date = ttk.Entry(top_frame, width=15, font=('Arial', 11))
ent_del_date.grid(row=0, column=5, padx=5, sticky='w')
ent_del_date.insert(0, (datetime.now() + timedelta(days=2)).strftime('%d-%m-%Y'))
tk.Label(top_frame, text="Cust DOB:").grid(row=0, column=6, sticky='e', padx=5)
ent_cust_dob = ttk.Entry(top_frame, width=15, font=('Arial', 11))
ent_cust_dob.grid(row=0, column=7, padx=5, sticky='w')
tk.Label(top_frame, text="Mobile No:").grid(row=1, column=0, sticky='e', padx=5, pady=10)
ent_mobile = SmartSearchEntry(
    top_frame,
    search_type="customer",
    width=20,
    font=('Arial', 11)
)
ent_mobile.grid(row=1, column=1, padx=5, sticky='ew')

# Load mobile + customer data
ent_mobile.load_data()
tk.Label(top_frame, text="Party Name:").grid(row=1, column=2, sticky='e', padx=5)
ent_cust_name = ttk.Entry(top_frame, width=30, font=('Arial', 11))
ent_cust_name.grid(row=1, column=3, padx=5, sticky='ew', columnspan=2)
tk.Label(top_frame, text="Address:").grid(row=1, column=5, sticky='e', padx=5)
ent_cust_addr = ttk.Entry(top_frame, width=35, font=('Arial', 11))
ent_cust_addr.grid(row=1, column=6, padx=5, columnspan=2, sticky='ew')

prod_box = ttk.LabelFrame(front_tab, text=' Particulars / Item Entry ', padding=15)
prod_box.pack(fill='x', padx=10, pady=5)
tk.Label(prod_box, text="Item Name").grid(row=0, column=0, padx=5, sticky='w')
tk.Label(prod_box, text="Qty").grid(row=0, column=1, padx=5, sticky='w')
tk.Label(prod_box, text="Rate").grid(row=0, column=2, padx=5, sticky='w')
tk.Label(prod_box, text="GST %").grid(row=0, column=3, padx=5, sticky='w')
tk.Label(prod_box, text="Disc (Rs)").grid(row=0, column=4, padx=5, sticky='w')
tk.Label(prod_box, text="Description (Auto)").grid(row=0, column=5, padx=5, sticky='w')

# --- REPLACED WITH SMART SEARCH ---
cmb_item = SmartSearchEntry(prod_box, search_type="item", width=25, font=('Arial', 11))
cmb_item.grid(row=1, column=0, padx=5, pady=5)
cmb_item.load_data() # Load items from Cloud in background
ent_qty = ttk.Entry(prod_box, width=5, font=('Arial', 11)); ent_qty.grid(row=1, column=1, padx=5)
ent_rate = ttk.Entry(prod_box, width=8, font=('Arial', 11)); ent_rate.grid(row=1, column=2, padx=5)
ent_gst = ttk.Entry(prod_box, width=5, font=('Arial', 11)); ent_gst.grid(row=1, column=3, padx=5); ent_gst.insert(0, "0")
ent_disc = ttk.Entry(prod_box, width=8, font=('Arial', 11)); ent_disc.grid(row=1, column=4, padx=5)
ent_other_desc = ttk.Entry(prod_box, width=20, font=('Arial', 11)); ent_other_desc.grid(row=1, column=5, padx=5)
# ---------- KEYBOARD FLOW ----------
ent_mobile.bind("<Return>", lambda e: ent_cust_name.focus())
ent_cust_name.bind("<Return>", lambda e: cmb_item.focus())
cmb_item.bind("<Return>", lambda e: ent_qty.focus())
ent_qty.bind("<Return>", lambda e: add_cart_item())

# Save bill shortcut
root.bind("<F10>", lambda e: add_sale())

btn_frame_mid = tk.Frame(prod_box, bg=COL_BG)
btn_frame_mid.grid(row=1, column=6, padx=15)
tk.Button(
    btn_frame_mid,
    text="➕ Add / Edit RX",
    command=open_lens_rx_selector,
    bg='#f59e0b',
    fg='black',
    width=14,
    font=('Arial', 10, 'bold')
).pack(side='left', padx=4)

tk.Button(
    btn_frame_mid,
    text="ADD (+)",
    command=add_cart_item,
    bg='#16a34a',
    fg='white',
    width=8
).pack(side='left', padx=2)


cols=('ID','Item','Details','Qty','GST','Disc','Total')
order_tree = ttk.Treeview(front_tab, columns=cols, show='headings', height=8)
for c in cols: order_tree.heading(c, text=c)
order_tree.column('ID', width=30); order_tree.column('Item', width=320); order_tree.column('Details', width=250)
order_tree.column('Qty', width=50); order_tree.column('GST', width=60); order_tree.column('Disc', width=60); order_tree.column('Total', width=80)
order_tree.tag_configure('row', background='#f1f5f9')
order_tree.pack(fill='both', padx=10, pady=5)
order_tree.bind("<Delete>", remove_cart_item)
tk.Button(front_tab, text="Remove Selected Item", command=remove_cart_item, bg='#ef4444', fg='white', font=('Arial', 9, 'bold')).pack(anchor='e', padx=10)

pay_box = tk.Frame(front_tab, bg='#e0f2fe', padx=15, pady=15, borderwidth=1, relief='solid')
pay_box.configure(highlightbackground="#2563eb", highlightthickness=2)
pay_box.pack(fill='x', padx=10, pady=10)
tk.Label(pay_box, text="Total Amount:", bg='#e0f2fe', font=('Arial', 12, 'bold')).pack(side='left', padx=5)
ent_total=ttk.Entry(pay_box,width=12, font=('Arial', 12, 'bold')); ent_total.pack(side='left', padx=5)
tk.Label(pay_box, text="Paid:", bg='#e0f2fe', font=('Arial', 12)).pack(side='left', padx=(20,5))
ent_paid=ttk.Entry(pay_box,width=12, font=('Arial', 12)); ent_paid.pack(side='left', padx=5); ent_paid.bind("<KeyRelease>", update_balance)
cmb_pay_mode = ttk.Combobox(pay_box, values=['Cash','UPI','Bank'], width=8, font=('Arial', 11)); cmb_pay_mode.current(0); cmb_pay_mode.pack(side='left', padx=5)
tk.Label(pay_box, text="Balance:", bg='#e0f2fe', font=('Arial', 12)).pack(side='left', padx=(20,5))
ent_balance = ttk.Entry(
    pay_box,
    width=12,
    font=('Arial', 12, 'bold'),
    foreground='red'
); ent_balance.pack(side='left', padx=5)
tk.Button(pay_box, text="SAVE BILL & PRINT", command=add_sale, bg='black', fg='white', width=20, height=2, font=('Arial', 10, 'bold')).pack(side='right', padx=10)

# TAB 2: ACCOUNTING
acc_tab = tk.Frame(nb, bg=COL_BG)
nb.add(acc_tab, text='  Accounting  ')

exp_frame = ttk.LabelFrame(acc_tab, text="Expenses", padding=10)
exp_frame.pack(fill='x', padx=10, pady=10)
cmb_exp_cat = ttk.Combobox(exp_frame, values=['Tea','Rent','Salary','Other'], width=15); cmb_exp_cat.pack(side='left', padx=5)
ent_exp_amt = ttk.Entry(exp_frame, width=12); ent_exp_amt.pack(side='left', padx=5)
ent_exp_note = ttk.Entry(exp_frame, width=25); ent_exp_note.pack(side='left', padx=5)
tk.Button(exp_frame, text="Add Expense", command=add_expense, bg='#ef4444', fg='white').pack(side='left', padx=10)

dash_frame = tk.Frame(acc_tab, padx=10, pady=10, bg=COL_BG)
dash_frame.pack(fill='both', expand=True)
filt_bar = tk.Frame(dash_frame, bg='#e2e8f0', pady=10)
filt_bar.pack(fill='x')
cmb_period = ttk.Combobox(filt_bar, values=['Today', 'This Week', 'This Month', 'Custom'], width=15, state='readonly')
cmb_period.current(0); cmb_period.pack(side='left', padx=10); cmb_period.bind("<<ComboboxSelected>>", on_period_change)
ent_date_start = ttk.Entry(filt_bar, width=12); ent_date_start.pack(side='left', padx=5)
ent_date_end = ttk.Entry(filt_bar, width=12); ent_date_end.pack(side='left', padx=5)
tk.Button(filt_bar, text="Update View", command=update_accounting_stats, bg=COL_BTN_MAIN, fg='white').pack(side='left', padx=15)
tk.Button(filt_bar, text="PDF Report", command=generate_financial_pdf, bg=COL_BTN_SEC, fg='white').pack(side='right', padx=15)

stat_grid = tk.Frame(dash_frame, pady=10, bg=COL_BG); stat_grid.pack(fill='x')
def mk_card(p, t, r, c):
    f = tk.Frame(p, borderwidth=1, relief="solid", bg='white'); f.grid(row=r, column=c, padx=10, pady=5, sticky='ew')
    tk.Label(f, text=t, font=('Arial', 10), bg='white', fg='gray').pack(pady=(10,0))
    l = tk.Label(f, text="0.00", font=('Arial', 16, 'bold'), bg='white', fg='#111827'); l.pack(pady=(0,10)); return l
stat_grid.columnconfigure(0, weight=1); stat_grid.columnconfigure(1, weight=1); stat_grid.columnconfigure(2, weight=1)
lbl_stat_sales = mk_card(stat_grid, "Total Sales", 0, 0); lbl_stat_exp = mk_card(stat_grid, "Expenses", 0, 1); lbl_stat_profit = mk_card(stat_grid, "Net Profit", 0, 2)

chart_frame = tk.Frame(dash_frame, bg='white', borderwidth=1, relief='solid'); chart_frame.pack(fill='both', expand=True, padx=10, pady=10)
pay_grid = tk.Frame(dash_frame, bg=COL_BG); pay_grid.pack(fill='x', pady=10)
tk.Label(pay_grid, text="Collection Breakdown:", font='bold', bg=COL_BG).pack(anchor='w', padx=10)
lbl_mode_cash = tk.Label(pay_grid, text="Cash: 0", fg='#16a34a', bg=COL_BG, font=('Arial', 11)); lbl_mode_cash.pack(side='left', padx=20)
lbl_mode_upi = tk.Label(pay_grid, text="UPI: 0", fg='#2563eb', bg=COL_BG, font=('Arial', 11)); lbl_mode_upi.pack(side='left', padx=20)
lbl_mode_bank = tk.Label(pay_grid, text="Bank: 0", fg='#9333ea', bg=COL_BG, font=('Arial', 11)); lbl_mode_bank.pack(side='left', padx=20)

# TAB 3: SEARCH & HISTORY
report_tab = tk.Frame(nb, bg=COL_BG)
nb.add(report_tab, text='  History & Edit  ')
# TAB 3.5: PRESCRIPTIONS
rx_tab = tk.Frame(nb, bg=COL_BG)
nb.add(rx_tab, text='  Prescription  ')
# ================= PRESCRIPTION TAB UI =================

rx_top = tk.Frame(rx_tab, bg='#e0f2fe', padx=10, pady=8)
rx_top.pack(fill='x', padx=10, pady=10)

tk.Label(
    rx_top,
    text="Search (Name / Mobile):",
    bg='#e0f2fe',
    font=('Arial', 11, 'bold')
).pack(side='left')

ent_rx_search = ttk.Entry(rx_top, width=30, font=('Arial', 11))
ent_rx_search.pack(side='left', padx=10)

# ================= RX LIVE SEARCH =================
def rx_live_search(event=None):
    load_prescriptions(ent_rx_search.get())

ent_rx_search.bind("<KeyRelease>", rx_live_search)
# ================= END RX LIVE SEARCH =================

rx_cols = (
    'ID','Customer','Mobile',
    'R-SPH','R-CYL','R-AXIS',
    'L-SPH','L-CYL','L-AXIS',
    'ADD','Lens'
)

rx_tree = ttk.Treeview(
    rx_tab,
    columns=rx_cols,
    show='headings',
    height=15
)

for c in rx_cols:
    rx_tree.heading(c, text=c)
    rx_tree.column(c, width=90)

rx_tree.column('Customer', width=180)
rx_tree.column('Mobile', width=120)

rx_tree.pack(fill='both', expand=True, padx=10, pady=5)
# ================= RX TAB EDIT BUTTON =================
def edit_rx_from_tab():
    sel = rx_tree.selection()
    if not sel:
        messagebox.showwarning("Select", "Please select a prescription first.")
        return

    power_id = rx_tree.item(sel[0])['values'][0]
    open_rx_editor(power_id)

tk.Button(
    rx_tab,
    text="✏️ Edit Selected Prescription",
    command=edit_rx_from_tab,
    bg='#f59e0b',
    fg='black',
    font=('Arial', 10, 'bold')
).pack(pady=10)
# ================= END RX TAB EDIT BUTTON =================

load_prescriptions()


# ================= END PRESCRIPTION TAB UI =================

btn_frame = tk.Frame(report_tab, pady=10, bg=COL_BG); btn_frame.pack(fill='x')

filter_frame = tk.Frame(report_tab, bg='#f1f5f9', padx=10, pady=8); filter_frame.pack(fill='x', padx=10, pady=(0,10))
tk.Label(filter_frame, text="From Date:", bg='#f1f5f9').pack(side='left'); ent_fdate = ttk.Entry(filter_frame, width=12); ent_fdate.pack(side='left', padx=5)
tk.Label(filter_frame, text="To Date:", bg='#f1f5f9').pack(side='left'); ent_tdate = ttk.Entry(filter_frame, width=12); ent_tdate.pack(side='left', padx=5)
today = datetime.now().strftime('%d-%m-%Y'); ent_fdate.insert(0, today); ent_tdate.insert(0, today)
tk.Label(filter_frame, text="Status:", bg='#f1f5f9').pack(side='left', padx=(10,2))
cmb_status = ttk.Combobox(filter_frame, values=['All', 'Pending', 'Ready', 'Delivered'], width=12, state='readonly'); cmb_status.current(0); cmb_status.pack(side='left', padx=5)

def filter_bills():
    sale_tree.delete(*sale_tree.get_children())
    q = ent_search.get()
    f_date = ent_fdate.get(); t_date = ent_tdate.get(); status = cmb_status.get()
    try: f = datetime.strptime(f_date, '%d-%m-%Y').date(); t = datetime.strptime(t_date, '%d-%m-%Y').date()
    except: messagebox.showerror("Date Error", "Date format should be DD-MM-YYYY"); return
    
    query = """SELECT bill_no,date,customer,mobile,item,total,balance,status,delivery_date FROM bills 
               WHERE (customer ILIKE %s OR mobile ILIKE %s OR bill_no::text ILIKE %s) ORDER BY bill_no DESC"""
    s_term = f"%{q}%"
    cursor.execute(query, (s_term, s_term, s_term))
    for r in cursor.fetchall():
        try:
            bill_date = datetime.strptime(r[1][:10], '%d-%m-%Y').date()
            if not (f <= bill_date <= t): continue
            if status != 'All' and r[7] != status: continue
            sale_tree.insert('', 'end', values=r, tags=(r[7],))
        except: pass

tk.Button(filter_frame, text="Apply Filter", bg='#2563eb', fg='white', command=lambda: filter_bills()).pack(side='left', padx=10)
tk.Button(filter_frame, text="Reset", bg='#6b7280', fg='white', command=lambda: [ent_search.delete(0,'end'), load_sales_report()]).pack(side='right')

search_frame = tk.Frame(report_tab, bg='#e0f2fe', padx=10, pady=8)
search_frame.pack(fill='x', padx=10, pady=(10,5))
tk.Label(search_frame, text="Search Bill:", bg='#e0f2fe', font=('Arial', 11, 'bold')).pack(side='left')
ent_search = ttk.Entry(search_frame, width=30, font=('Arial', 11)); ent_search.pack(side='left', padx=8)

def search_bill_live(event=None):
    q = ent_search.get()
    sale_tree.delete(*sale_tree.get_children())
    query = """SELECT bill_no,date,customer,mobile,item,total,balance,status,delivery_date
               FROM bills WHERE bill_no::text ILIKE %s OR mobile ILIKE %s OR customer ILIKE %s
               ORDER BY bill_no DESC"""
    search_term = f"%{q}%"
    cursor.execute(query, (search_term, search_term, search_term))
    for r in cursor.fetchall():
        sale_tree.insert('', 'end', values=r, tags=(r[7],))

ent_search.bind("<KeyRelease>", search_bill_live)
tk.Button(search_frame, text="Clear", command=lambda: [ent_search.delete(0,'end'), load_sales_report()], bg='#ef4444', fg='white').pack(side='right', padx=5)
tk.Button(btn_frame, text="Reprint Bill", command=reprint_old_bill, bg=COL_BTN_SEC, fg='white').pack(side='right', padx=5)
tk.Button(btn_frame, text="📈 Eye History", command=show_patient_history, bg='#7c3aed', fg='white').pack(side='right', padx=5)
tk.Button(
    btn_frame,
    text="✏️ Edit Lens RX",
    command=choose_rx_item_from_bill,
    bg='#f59e0b',
    fg='black'
).pack(side='right', padx=5)



tk.Button(btn_frame, text="Update Payment", command=update_payment_popup, bg='#059669', fg='white').pack(side='right', padx=5)
tk.Button(btn_frame, text="Edit Customer", command=edit_customer_popup, bg='#d97706', fg='white').pack(side='right', padx=5)
tk.Button(btn_frame, text="WhatsApp", command=send_whatsapp_msg, bg='#25D366', fg='white').pack(side='right', padx=5)
tk.Button(btn_frame, text="Mark Delivered", command=update_status_btn, bg='#3b82f6', fg='white').pack(side='right', padx=5)

# --- CANCEL BILL BUTTON ---
def cancel_bill():
    sel = sale_tree.selection()
    if not sel: return
    bill_no = sale_tree.item(sel[0])['values'][0]
    
    if messagebox.askyesno("Cancel Bill", f"Are you sure you want to CANCEL Bill #{bill_no}?"):
        cursor.execute("UPDATE bills SET status='Cancelled', balance=0, paid=0 WHERE bill_no=%s", (bill_no,))
        conn.commit()
        load_sales_report()
        update_dashboard()
        messagebox.showinfo("Done", "Bill Cancelled")

tk.Button(btn_frame, text="❌ Cancel Bill", command=cancel_bill, bg='#ef4444', fg='white').pack(side='right', padx=5)


sale_tree = ttk.Treeview(report_tab, columns=('Bill','Date','Cust','Mob','Items','Total','Bal','Status','Del. Date'), show='headings')
for c in sale_tree['columns']: sale_tree.heading(c, text=c); sale_tree.column(c, width=100)
sale_tree.column('Items', width=250)
sale_tree.pack(fill='both', expand=True, padx=10, pady=5)
load_sales_report()

# TAB 4: INVENTORY
inv_tab = tk.Frame(nb, bg=COL_BG)
nb.add(inv_tab, text='  Inventory  ')
i_frame = tk.Frame(inv_tab, padx=10, pady=10, bg=COL_BG)
i_frame.pack(fill='x')
i_type = ttk.Combobox(i_frame, values=['Frame','Lens','Other'], width=10); i_type.pack(side='left', padx=5)
i_name = ttk.Entry(i_frame, width=20); i_name.pack(side='left', padx=5)
i_qty = ttk.Entry(i_frame, width=8); i_qty.pack(side='left', padx=5)
tk.Label(i_frame, text="Buy:", bg=COL_BG).pack(side='left'); i_cost = ttk.Entry(i_frame, width=10); i_cost.pack(side='left', padx=5)
tk.Label(i_frame, text="Sell:", bg=COL_BG).pack(side='left'); i_price = ttk.Entry(i_frame, width=10); i_price.pack(side='left', padx=5)

# --- FIXED FUNCTIONS (Prevents "Cursor Closed" Error) ---
def add_inv_btn():
    try:
        cur = conn.cursor() # Open fresh cursor
        cur.execute("INSERT INTO inventory (type,name,brand,qty,price,cost_price) VALUES (%s,%s,'',%s,%s,%s)", 
                    (i_type.get(), i_name.get(), int(i_qty.get()), float(i_price.get()), float(i_cost.get() or 0)))
        conn.commit()
        cur.close() # Close properly
        
        update_inventory_list()
        load_inv_list()
        cmb_item.load_data()
        messagebox.showinfo("Done", "Item Added Successfully")
    except Exception as e:
        conn.rollback()
        messagebox.showerror("Error", str(e))

    
def load_inv_list():
    inv_tree.delete(*inv_tree.get_children())
    try:
        cur = conn.cursor() # Open fresh cursor
        cur.execute("SELECT type,name,qty,cost_price,price FROM inventory")
        for r in cur.fetchall():
            inv_tree.insert('', 'end', values=r)
        cur.close()
    except: pass

tk.Button(i_frame, text="Add Item", command=add_inv_btn, bg=COL_BTN_MAIN, fg='white').pack(side='left', padx=15)
inv_tree = ttk.Treeview(inv_tab, columns=('Type','Name','Qty','Buy Price','Sell Price'), show='headings')
inv_tree.pack(fill='both', expand=True, padx=10, pady=5)
for c in inv_tree['columns']: inv_tree.heading(c, text=c)

# --- START OF FIX: RIGHT-CLICK MENU FOR INVENTORY ---
inv_menu = tk.Menu(root, tearoff=0)
inv_menu.add_command(label="✏️ Edit Item", command=lambda: edit_inv_popup())
inv_menu.add_command(label="❌ Delete Item", command=lambda: delete_inv_item())

def show_inv_menu(event):
    try:
        inv_tree.selection()[0] 
        inv_menu.tk_popup(event.x_root, event.y_root)
    except: pass

inv_tree.bind("<Button-3>", show_inv_menu) # Right-click on Windows

def delete_inv_item():
    try:
        sel = inv_tree.selection()[0]
        name = inv_tree.item(sel)['values'][1]
        if messagebox.askyesno("Delete", f"Delete '{name}' permanently?"):
            cur = conn.cursor() # FIX
            cur.execute("DELETE FROM inventory WHERE name=%s", (name,))
            conn.commit()
            cur.close() # FIX
            update_inventory_list()
            load_inv_list()
    except: pass

def edit_inv_popup():
    try:
        sel = inv_tree.selection()[0]
        vals = inv_tree.item(sel)['values']
        old_name = vals[1]
        
        win = tk.Toplevel(root)
        win.title("Edit Item")
        win.geometry("300x250")
        
        tk.Label(win, text="Name:").pack(); e_n = ttk.Entry(win); e_n.pack(); e_n.insert(0, vals[1])
        tk.Label(win, text="Qty:").pack(); e_q = ttk.Entry(win); e_q.pack(); e_q.insert(0, vals[2])
        tk.Label(win, text="Price:").pack(); e_p = ttk.Entry(win); e_p.pack(); e_p.insert(0, vals[4])
        
        def save():
            try:
                cur = conn.cursor() # FIX
                cur.execute("UPDATE inventory SET name=%s, qty=%s, price=%s WHERE name=%s", 
                            (e_n.get(), e_q.get(), e_p.get(), old_name))
                conn.commit()
                cur.close() # FIX
                update_inventory_list(); load_inv_list(); win.destroy()
            except Exception as e: messagebox.showerror("Error", str(e))
            
        tk.Button(win, text="Update", command=save, bg='#16a34a', fg='white').pack(pady=10)
    except: pass
# --- END OF FIX ---

load_inv_list()

# TAB 5: SETTINGS
set_tab = tk.Frame(nb, bg=COL_BG)
nb.add(set_tab, text='  Company Settings  ')

# --- Layout Frames ---
left_pane = tk.Frame(set_tab, bg=COL_BG)
left_pane.pack(side='left', fill='both', expand=True, padx=20, pady=20)
right_pane = tk.Frame(set_tab, bg=COL_BG)
right_pane.pack(side='right', fill='both', expand=True, padx=20, pady=20)

# --- Left Column: Company Info ---
lbl_frame_info = ttk.LabelFrame(left_pane, text=" Company Information ")
lbl_frame_info.pack(fill='x', pady=5)

def mk_set_entry(parent, label, key):
    f = tk.Frame(parent, bg=COL_BG)
    f.pack(fill='x', pady=5, padx=5)
    tk.Label(f, text=label, width=15, anchor='w').pack(side='left')
    e = ttk.Entry(f, width=30)
    e.insert(0, get_setting(key))
    e.pack(side='right', expand=True, fill='x')
    return e

e_shop_name = mk_set_entry(lbl_frame_info, "Shop Name:", "shop_name")
e_shop_addr = mk_set_entry(lbl_frame_info, "Address:", "shop_address")
e_shop_cont = mk_set_entry(lbl_frame_info, "Contact No:", "shop_contact")
e_shop_email = mk_set_entry(lbl_frame_info, "Email ID:", "shop_email")

# --- Tax & Bank Info ---
lbl_frame_tax = ttk.LabelFrame(left_pane, text=" Tax & Bank Details ")
lbl_frame_tax.pack(fill='x', pady=15)
e_shop_gst = mk_set_entry(lbl_frame_tax, "GST TIN:", "shop_gstin")
e_shop_bank = mk_set_entry(lbl_frame_tax, "Bank/UPI:", "bank_details")

# --- START OF FIX: CHANGE PASSWORD BUTTON ---
lbl_frame_sec = ttk.LabelFrame(left_pane, text=" Security ")
lbl_frame_sec.pack(fill='x', pady=15)

def change_pass_popup():
    win = tk.Toplevel(root)
    win.title("Change Password")
    win.geometry("300x200")
    
    tk.Label(win, text="New Password:").pack(pady=5)
    e_new = ttk.Entry(win, show="*"); e_new.pack()
    
    def save_pass():
        if e_new.get():
            cursor.execute(
    "UPDATE users SET password=%s WHERE username=%s",
    (hash_pass(e_new.get()), 'admin')
)


            conn.commit()
            messagebox.showinfo("Success", "Password Changed!")
            win.destroy()
            
    tk.Button(win, text="Save Password", command=save_pass, bg='#ef4444', fg='white').pack(pady=10)

tk.Button(lbl_frame_sec, text="🔒 Change Admin Password", command=change_pass_popup, bg='#f59e0b', fg='black').pack(fill='x', padx=5, pady=5)
# --- END OF FIX ---

# --- Right Column: Branding & PDF ---
lbl_frame_logo = ttk.LabelFrame(right_pane, text=" Branding ")
lbl_frame_logo.pack(fill='x', pady=5)

def upload_logo():
    path = filedialog.askopenfilename(filetypes=[("Image Files", "*.png;*.jpg;*.jpeg")])
    if path:
        dest = os.path.join(APP_PATH, 'logo.png')
        try:
            shutil.copy(path, dest)
            messagebox.showinfo("Success", "Logo Updated! Restart App to see changes.")
        except Exception as e:
            messagebox.showerror("Error", str(e))

tk.Button(lbl_frame_logo, text="Upload Logo (Browse...)", command=upload_logo, bg='#4b5563', fg='white').pack(pady=10)
tk.Label(lbl_frame_logo, text="(Recommended: Transparent PNG)", fg='gray', bg=COL_BG).pack()

# --- Terms & Conditions ---
lbl_frame_terms = ttk.LabelFrame(right_pane, text=" Bill Terms & Conditions ")
lbl_frame_terms.pack(fill='both', expand=True, pady=15)
txt_terms = tk.Text(lbl_frame_terms, height=8, width=30, font=('Arial', 9))
txt_terms.pack(fill='both', expand=True, padx=5, pady=5)
txt_terms.insert('1.0', get_setting('shop_terms'))

# --- Save Button ---
def save_settings_pro():
    save_setting('shop_name', e_shop_name.get())
    save_setting('shop_address', e_shop_addr.get())
    save_setting('shop_contact', e_shop_cont.get())
    save_setting('shop_email', e_shop_email.get())
    save_setting('shop_gstin', e_shop_gst.get())
    save_setting('bank_details', e_shop_bank.get())
    save_setting('shop_terms', txt_terms.get("1.0", "end-1c"))
    
    lbl_header.config(text=e_shop_name.get()) 
    messagebox.showinfo("Saved", "Company Settings Updated Successfully!")

tk.Button(set_tab, text="✅ UPDATE COMPANY SETTINGS", command=save_settings_pro, 
          bg='#16a34a', fg='white', font=('Arial', 12, 'bold'), height=2).pack(side='bottom', fill='x', padx=20, pady=20)

def check_today_birthdays():
    try:
        today = datetime.now().strftime('%d-%m')
        cursor.execute("SELECT name, mobile, dob FROM customers WHERE dob LIKE %s", (today+'%',))
        rows = cursor.fetchall()
        if rows:
            msg = "🎉 Today is Customer Birthday 🎉\n\n"
            for r in rows: msg += f"• {r[0]}  ({r[1]})\n"
            messagebox.showinfo("Birthday Reminder", msg)
    except: pass

# ==========================================
# 🚀 AUTOMATIC REFRESH ENGINE (No Buttons Needed)
# ==========================================
def on_tab_change(event):
    # 1. Force Close any stuck Search Popups
    try:
        ent_mobile.lb_frame.withdraw()
        cmb_item.lb_frame.withdraw()
    except: pass

    # 2. Identify which tab is open
    selected_tab = nb.index(nb.select())
    
    # 3. Refresh Data based on Tab
    if selected_tab == 0:   # Dashboard
        update_dashboard()
        
    elif selected_tab == 1: # New Bill
        # Auto-download latest Customers & Items in background
        ent_mobile.load_data()
        cmb_item.load_data()
        
    elif selected_tab == 2: # Accounting
        update_accounting_stats()
        
    elif selected_tab == 3: # History & Edit
        load_sales_report() # Auto-refresh the bill list
        
    elif selected_tab == 4: # Prescription
        load_prescriptions()
        
    elif selected_tab == 5: # Inventory
        load_inv_list()

nb.bind("<<NotebookTabChanged>>", on_tab_change)

# Run once at startup to fill data immediately
root.after(1000, update_dashboard)

if __name__ == "__main__":
    on_period_change()
    update_inventory_list()
    check_today_birthdays()
    root.mainloop()