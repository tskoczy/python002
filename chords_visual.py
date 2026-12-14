# Importowanie biblioteki do tworzenia interfejsu graficznego (GUI)
import tkinter as tk
from tkinter import filedialog, messagebox, ttk  # Okna dialogowe i widgety GUI

# Importowanie biblioteki do operacji na wyrażeniach regularnych (parsowanie nazw akordów)
import re
import json
import os

# Importowanie OpenCV do przetwarzania obrazu i generatora wideo MP4
import cv2

# Importowanie NumPy do tablic numerycznych (konwersja klatek obrazu)
import numpy as np

# Importowanie Pillow (PIL) do zaawansowanego rysowania tekstu i klatek
from PIL import Image, ImageDraw, ImageFont, ImageTk


class ChordifyTwoRowPlayer:
    def __init__(self, root):
        """Inicjalizacja głównego okna i zmiennych stanu aplikacji."""
        self.root = root
        self.root.title("Chordify Visualizer z bezpośrednim eksportem do MP4")
        self.root.geometry("850x950")
        self.root.configure(bg="#1e1e1e")  # Ciemne tło okna

        # Lista akordów odtwarzana sekwencyjnie (każdy element odpowiada jednemu beatowi).
        # Początkowo wszystkie beaty są puste i są uzupełniane z list rozwijanych w GUI.
        self.chord_roots = [
            "C", "C#", "Db", "D", "D#", "Eb", "E", "F",
            "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B"
        ]
        self.chord_suffixes = [
            "", "m", "5", "6", "7", "m7", "maj7",
            "9", "add9", "sus2", "sus4", "dim", "aug"
        ]
        self.chord_options = [""] + [
            root + suffix
            for root in self.chord_roots
            for suffix in self.chord_suffixes
        ]

        self.measure_index = 0
        self.chord_editor_vars = []
        self.chords = []
        self.copy_measure_count_var = tk.StringVar(value="1")
        
        # Domyślne tempo utworów w uderzeniach na minutę (Beats Per Minute)
        self.bpm = 120
        # Stan odtwarzania w GUI (True = odtwarza, False = zatrzymany)
        self.is_playing = False
        # Indeks aktualnie odtwarzanego uderzenia/kroku
        self.current_step = 0
        self.diagram_chord_index = 0
        # Identyfikator timera dla funkcji root.after
        self.after_id = None
        # Flaga określająca, czy w danej chwili trwa animacja przejścia rzędów
        self.is_animating = False
        # Kierunek animacji zmiany taktu: -1 = w górę, 1 = w dół
        self.measure_anim_direction = 0
        self.is_measure_animating = False

        # Flaga odpowiadająca za to, czy trwa faza szarego przedtaktu
        self.is_preroll_phase = False

        # Domyślne metrum
        self.time_signature = "4/4"
        self.beats_per_measure = 4

        # Wymiary podstawowe płótna (Canvas)
        self.canvas_width = 600
        self.canvas_height = 380
        self.top_y = 30
        self.bottom_y = 145

        # Tworzenie zmiennej Tkintera do przełączania metrum
        self.time_signature_var = tk.StringVar(value="4/4")
        self.measure_rotation_var = tk.BooleanVar(value=False)
        self.diagram_rotation_var = tk.StringVar(value="180°")
        self.diagram_show_name_var = tk.BooleanVar(value=False)
        self.diagram_show_fingers_var = tk.BooleanVar(value=False)
        self.export_separate_videos_var = tk.BooleanVar(value=False)
        self.selected_diagram_chord = None
        self.diagram_image = None
        self.diagram_overrides = {}
        self.export_diagram_cache = {}
        self.export_diagram_active = False
        self.export_diagram_only = False
        self.syncing_diagram_selection = False

        # Najpierw definiujemy wymiary kafelków, a potem budujemy GUI
        self.update_layout_params()
        self.ensure_chord_count(measure_count=20)
        self.setup_ui()

    def update_layout_params(self):
        """Dostosowuje rozmiary kafelków i ich odstępy w zależności od metrum."""
        sig = self.time_signature_var.get()
        self.time_signature = sig

        if sig == "3/4":
            self.beats_per_measure = 3
            self.top_tile_size = 95
            self.top_gap = 24
            self.bottom_tile_size = 58
            self.bottom_gap = 14
        elif sig == "6/8":
            self.beats_per_measure = 6
            self.top_tile_size = 70
            self.top_gap = 12
            self.bottom_tile_size = 42
            self.bottom_gap = 8
        else:  # 4/4
            self.beats_per_measure = 4
            self.top_tile_size = 90
            self.top_gap = 20
            self.bottom_tile_size = 54
            self.bottom_gap = 12

    def ensure_chord_count(self, measure_count=4):
        """Utrzymuje listę akordów jako pełne takty z pustymi polami."""
        target_count = measure_count * self.beats_per_measure
        if len(self.chords) < target_count:
            self.chords.extend([""] * (target_count - len(self.chords)))
        elif len(self.chords) > target_count:
            del self.chords[target_count:]

    def on_time_signature_change(self, value):
        """Obsługa zmiany metrum w interfejsie."""
        self.update_layout_params()
        measure_count = max(1, len(self.chords) // max(self.beats_per_measure, 1))
        remainder = len(self.chords) % max(self.beats_per_measure, 1)
        if remainder:
            measure_count += 1
        self.ensure_chord_count(measure_count)
        self.measure_index = min(self.measure_index, measure_count - 1)
        self.reset()

    def reset(self):
        """Zatrzymuje odtwarzanie i resetuje widok do pierwszego akordu."""
        if self.is_playing:
            self.toggle_play()

        self.measure_index = 0
        self.current_step = 0
        self.is_animating = False
        self.is_measure_animating = False
        self.measure_anim_direction = 0
        self.is_preroll_phase = False
        self.draw_view(0.0)
        self.update_chord_editor()
        self.sync_diagram_to_chord(self.chords[self.current_step])
        self.status_label.config(text="Zresetowano do początku.", fg="#00FF00")

    def save_session(self):
        """Zapisuje takty, akordy oraz powiązane ustawienia do pliku JSON."""
        try:
            bpm = int(self.bpm_entry.get())
            if bpm <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror("Nieprawidłowe tempo", "BPM musi być dodatnią liczbą całkowitą.")
            return

        output_dir = filedialog.askdirectory(
            title="Wybierz folder do zapisania układu akordów"
        )
        if not output_dir:
            return

        directory_name = os.path.basename(os.path.normpath(output_dir))
        filename = os.path.join(output_dir, directory_name + "_akordy.json")

        session_data = {
            "version": 1,
            "chords": self.chords,
            "time_signature": self.time_signature,
            "bpm": bpm,
            "current_step": self.current_step,
            "diagram_overrides": {
                str(index): chord
                for index, chord in self.diagram_overrides.items()
            },
            "selected_diagram_chord": self.selected_diagram_chord,
            "diagram_rotation": self.diagram_rotation_var.get(),
            "diagram_show_name": self.diagram_show_name_var.get(),
            "diagram_show_fingers": self.diagram_show_fingers_var.get(),
            "measure_rotation": self.measure_rotation_var.get(),
            "export_separate_videos": self.export_separate_videos_var.get()
        }

        try:
            with open(filename, "w", encoding="utf-8") as session_file:
                json.dump(session_data, session_file, ensure_ascii=False, indent=2)
        except OSError as error:
            messagebox.showerror("Błąd zapisu", f"Nie udało się zapisać pliku:\n{error}")
            return

        self.status_label.config(text="Zapisano układ akordów.", fg="#00FF00")

    def validate_session_data(self, data):
        """Sprawdza strukturę i wartości wczytywanego pliku sesji."""
        if (
            not isinstance(data, dict)
            or type(data.get("version")) is not int
            or data.get("version") != 1
        ):
            raise ValueError("Nieobsługiwany format pliku sesji.")

        time_signature = data.get("time_signature")
        if not isinstance(time_signature, str):
            raise ValueError("Nieprawidłowe metrum.")
        beats_per_measure = {"4/4": 4, "3/4": 3, "6/8": 6}.get(time_signature)
        if beats_per_measure is None:
            raise ValueError("Nieprawidłowe metrum.")

        chords = data.get("chords")
        if (
            not isinstance(chords, list)
            or not chords
            or len(chords) % beats_per_measure != 0
            or any(not isinstance(chord, str) for chord in chords)
        ):
            raise ValueError("Lista akordów musi zawierać pełne takty.")

        bpm = data.get("bpm")
        if not isinstance(bpm, int) or isinstance(bpm, bool) or bpm <= 0:
            raise ValueError("Tempo BPM musi być dodatnią liczbą całkowitą.")

        current_step = data.get("current_step", 0)
        if (
            not isinstance(current_step, int)
            or isinstance(current_step, bool)
            or not 0 <= current_step < len(chords)
        ):
            raise ValueError("Nieprawidłowa pozycja odtwarzania.")

        overrides_data = data.get("diagram_overrides", {})
        if not isinstance(overrides_data, dict):
            raise ValueError("Nieprawidłowa lista ręcznych diagramów.")

        diagram_overrides = {}
        for index_text, chord_name in overrides_data.items():
            if (
                not isinstance(index_text, str)
                or not index_text.isdecimal()
                or not isinstance(chord_name, str)
                or chord_name not in CHORD_DATABASE
            ):
                raise ValueError("Nieprawidłowy ręczny wybór diagramu.")
            index = int(index_text)
            if index >= len(chords):
                raise ValueError("Ręczny wybór diagramu wskazuje nieistniejący beat.")
            diagram_overrides[index] = chord_name

        diagram_rotation = data.get("diagram_rotation")
        if diagram_rotation not in ("0°", "90° w lewo", "180°"):
            raise ValueError("Nieprawidłowy obrót diagramu.")

        selected_diagram_chord = data.get("selected_diagram_chord")
        if selected_diagram_chord is not None and (
            not isinstance(selected_diagram_chord, str)
            or selected_diagram_chord not in CHORD_DATABASE
        ):
            raise ValueError("Nieprawidłowy wybrany diagram.")
        if (
            selected_diagram_chord is not None
            and current_step not in diagram_overrides
            and chords[current_step].strip()
        ):
            diagram_overrides[current_step] = selected_diagram_chord

        boolean_settings = (
            "diagram_show_name",
            "diagram_show_fingers",
            "measure_rotation"
        )
        if any(type(data.get(setting)) is not bool for setting in boolean_settings):
            raise ValueError("Nieprawidłowe ustawienia opcji.")
        if "export_diagram" in data and type(data["export_diagram"]) is not bool:
            raise ValueError("Nieprawidłowe ustawienia opcji.")
        export_separate_videos = data.get("export_separate_videos", False)
        if type(export_separate_videos) is not bool:
            raise ValueError("Nieprawidłowe ustawienia eksportu.")

        return {
            "chords": chords,
            "time_signature": time_signature,
            "bpm": bpm,
            "current_step": current_step,
            "diagram_overrides": diagram_overrides,
            "selected_diagram_chord": selected_diagram_chord,
            "diagram_rotation": diagram_rotation,
            "diagram_show_name": data["diagram_show_name"],
            "diagram_show_fingers": data["diagram_show_fingers"] and diagram_rotation == "0°",
            "measure_rotation": data["measure_rotation"],
            "export_separate_videos": export_separate_videos
        }

    def load_session(self):
        """Wczytuje takty, akordy i ustawienia z pliku JSON."""
        filename = filedialog.askopenfilename(
            filetypes=[("Pliki JSON", "*.json"), ("Wszystkie pliki", "*.*")],
            title="Wczytaj układ akordów"
        )
        if not filename:
            return

        try:
            with open(filename, "r", encoding="utf-8") as session_file:
                session_data = json.load(session_file)
        except (OSError, json.JSONDecodeError) as error:
            messagebox.showerror("Błąd wczytywania", f"Nie udało się wczytać pliku:\n{error}")
            return

        try:
            session = self.validate_session_data(session_data)
        except ValueError as error:
            messagebox.showerror("Nieprawidłowy plik", str(error))
            return

        if self.is_playing:
            self.toggle_play()

        self.time_signature_var.set(session["time_signature"])
        self.update_layout_params()
        self.chords = session["chords"]
        self.current_step = 0
        self.measure_index = 0
        self.diagram_overrides = session["diagram_overrides"]
        self.diagram_rotation_var.set(session["diagram_rotation"])
        self.diagram_show_name_var.set(session["diagram_show_name"])
        self.diagram_show_fingers_var.set(session["diagram_show_fingers"])
        self.measure_rotation_var.set(session["measure_rotation"])
        self.export_separate_videos_var.set(session["export_separate_videos"])
        self.selected_diagram_chord = None
        self.bpm = session["bpm"]
        self.bpm_entry.delete(0, tk.END)
        self.bpm_entry.insert(0, str(self.bpm))
        self.is_animating = False
        self.is_measure_animating = False
        self.measure_anim_direction = 0

        self.diagram_chord_list.selection_clear(0, tk.END)
        self.on_diagram_rotation_change()
        self.update_chord_editor()
        self.draw_view()
        self.sync_diagram_to_chord(self.chords[self.current_step])
        self.status_label.config(text="Wczytano układ akordów.", fg="#00FF00")

    def setup_ui(self):
        """Tworzenie widgetów interfejsu użytkownika (przyciski, pola wprowadzania, płótno)."""
        control_frame = tk.Frame(self.root, bg="#1e1e1e")
        control_frame.pack(pady=12)

        # Pole wyboru metrum
        tk.Label(control_frame, text="Metrum:", fg="white", bg="#1e1e1e", font=("Arial", 11, "bold")).pack(side=tk.LEFT, padx=(5, 2))
        time_sig_menu = tk.OptionMenu(
            control_frame, 
            self.time_signature_var, 
            "4/4", "3/4", "6/8", 
            command=self.on_time_signature_change
        )
        time_sig_menu.config(bg="#2d2d2d", fg="white", activebackground="#444444", activeforeground="white", highlightthickness=0, font=("Arial", 10, "bold"))
        time_sig_menu["menu"].config(bg="#2d2d2d", fg="white")
        time_sig_menu.pack(side=tk.LEFT, padx=(0, 10))

        # Etykieta i pole tekstowe dla tempa BPM
        tk.Label(control_frame, text="BPM:", fg="white", bg="#1e1e1e", font=("Arial", 11, "bold")).pack(side=tk.LEFT, padx=2)
        self.bpm_entry = tk.Entry(control_frame, width=5, font=("Arial", 11), justify="center")
        self.bpm_entry.insert(0, str(self.bpm))
        self.bpm_entry.pack(side=tk.LEFT, padx=5)

        # Przycisk Start / Stop
        self.start_btn = tk.Button(control_frame, text="Start", command=self.toggle_play, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"), width=7)
        self.start_btn.pack(side=tk.LEFT, padx=5)

        # Przycisk eksportu do wideo MP4
        self.export_btn = tk.Button(control_frame, text="Eksportuj do MP4", command=self.export_to_mp4, bg="#2196F3", fg="white", font=("Arial", 10, "bold"))
        self.export_btn.pack(side=tk.LEFT, padx=8)

        tk.Checkbutton(
            control_frame,
            text="Osobne MP4: takty + gryf",
            variable=self.export_separate_videos_var,
            bg="#1e1e1e",
            fg="white",
            activebackground="#1e1e1e",
            activeforeground="white",
            selectcolor="#2d2d2d",
            highlightthickness=0,
            font=("Arial", 9)
        ).pack(side=tk.LEFT, padx=3)

        file_controls = tk.Frame(self.root, bg="#1e1e1e")
        file_controls.pack(pady=(0, 8))

        self.reset_btn = tk.Button(
            file_controls,
            text="Reset",
            command=self.reset,
            bg="#ff9800",
            fg="white",
            font=("Arial", 11, "bold"),
            width=10,
            height=1
        )
        self.reset_btn.pack(side=tk.LEFT, padx=6)

        tk.Button(
            file_controls,
            text="Zapisz układ",
            command=self.save_session,
            bg="#555555",
            fg="white",
            font=("Arial", 10, "bold"),
            width=16,
            height=1
        ).pack(side=tk.LEFT, padx=6)
        tk.Button(
            file_controls,
            text="Wczytaj układ",
            command=self.load_session,
            bg="#555555",
            fg="white",
            font=("Arial", 10, "bold"),
            width=16,
            height=1
        ).pack(side=tk.LEFT, padx=6)

        # Etykieta stanu
        self.status_label = tk.Label(self.root, text="", fg="#00FF00", bg="#1e1e1e", font=("Arial", 10))
        self.status_label.pack(pady=2)

        # Edytor akordów dla aktualnego taktu
        editor_frame = tk.Frame(self.root, bg="#1e1e1e")
        editor_frame.pack(pady=(2, 4))

        nav_frame = tk.Frame(editor_frame, bg="#1e1e1e")
        nav_frame.pack()

        self.measure_rotation_check = tk.Checkbutton(
            nav_frame,
            text="Rotacja",
            variable=self.measure_rotation_var,
            bg="#1e1e1e",
            fg="white",
            activebackground="#1e1e1e",
            activeforeground="white",
            selectcolor="#2d2d2d",
            highlightthickness=0,
            font=("Arial", 9, "bold")
        )
        self.measure_rotation_check.pack(side=tk.LEFT, padx=(3, 6))

        self.measure_label = tk.Label(
            nav_frame, text="", fg="white", bg="#1e1e1e",
            font=("Arial", 10, "bold"), width=12
        )
        self.measure_label.pack(side=tk.LEFT, padx=3)

        tk.Button(
            nav_frame, text="+ Takt", command=self.add_measure,
            bg="#4CAF50", fg="white", font=("Arial", 9, "bold"), width=8
        ).pack(side=tk.LEFT, padx=3)

        tk.Button(
            nav_frame, text="- Takt", command=self.remove_measure,
            bg="#f44336", fg="white", font=("Arial", 9, "bold"), width=8
        ).pack(side=tk.LEFT, padx=3)

        measure_actions = tk.Frame(editor_frame, bg="#1e1e1e")
        measure_actions.pack(fill=tk.X, padx=3, pady=(4, 0))

        self.clear_measure_btn = tk.Button(
            measure_actions,
            text="Wyczyść takt",
            command=self.clear_current_measure,
            bg="#795548",
            fg="white",
            font=("Arial", 9, "bold")
        )
        self.clear_measure_btn.pack(side=tk.RIGHT, padx=3)

        copy_controls = tk.Frame(measure_actions, bg="#1e1e1e")
        copy_controls.pack(side=tk.RIGHT, padx=3)
        tk.Label(
            copy_controls,
            text="Kopiuj ostatnie:",
            fg="white",
            bg="#1e1e1e",
            font=("Arial", 9, "bold")
        ).pack(side=tk.LEFT, padx=(0, 3))
        self.copy_measure_count_menu = ttk.Combobox(
            copy_controls,
            textvariable=self.copy_measure_count_var,
            values=("1", "2", "4", "8"),
            width=3,
            state="readonly"
        )
        self.copy_measure_count_menu.pack(side=tk.LEFT, padx=3)
        self.copy_measure_count_menu.bind(
            "<<ComboboxSelected>>",
            lambda _event: self.update_measure_action_states()
        )
        self.copy_measures_btn = tk.Button(
            copy_controls,
            text="taktów",
            command=lambda: self.copy_recent_measures(
                int(self.copy_measure_count_var.get())
            ),
            bg="#555555",
            fg="white",
            font=("Arial", 9, "bold")
        )
        self.copy_measures_btn.pack(side=tk.LEFT, padx=3)

        self.chord_editor_frame = tk.Frame(editor_frame, bg="#1e1e1e")
        self.chord_editor_frame.pack(pady=(5, 0))

        # Główny obszar roboczy (Canvas) do renderowania kafelków akordów
        self.canvas = tk.Canvas(self.root, width=self.canvas_width, height=self.canvas_height, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(pady=5)
        self.canvas.bind("<Button-1>", self.select_beat)
        self.canvas.bind("<Button-3>", self.open_beat_chord_menu)
        self.canvas.bind("<MouseWheel>", self.on_measure_mousewheel)

        diagram_panel = tk.LabelFrame(
            self.root,
            text="Diagram akordu na gryfie",
            bg="#1e1e1e",
            fg="white",
            padx=6,
            pady=5,
            font=("Arial", 10, "bold")
        )
        diagram_panel.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 8))

        chord_list_frame = tk.Frame(diagram_panel, bg="#1e1e1e")
        chord_list_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))

        tk.Label(
            chord_list_frame,
            text="Wybierz akord:",
            fg="white",
            bg="#1e1e1e",
            font=("Arial", 9, "bold")
        ).pack(anchor="w")

        list_container = tk.Frame(chord_list_frame, bg="#1e1e1e")
        list_container.pack(fill=tk.Y, expand=True, pady=(3, 0))

        chord_scrollbar = tk.Scrollbar(list_container)
        chord_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.diagram_chord_list = tk.Listbox(
            list_container,
            width=12,
            height=9,
            bg="#252525",
            fg="white",
            selectbackground="#4a6984",
            selectforeground="white",
            exportselection=False,
            yscrollcommand=chord_scrollbar.set,
            font=("Arial", 10)
        )
        self.diagram_chord_list.pack(side=tk.LEFT, fill=tk.Y)
        chord_scrollbar.config(command=self.diagram_chord_list.yview)

        for chord_name in CHORD_DATABASE:
            self.diagram_chord_list.insert(tk.END, chord_name)
        self.diagram_chord_list.bind("<<ListboxSelect>>", self.on_diagram_chord_select)

        diagram_preview_frame = tk.Frame(diagram_panel, bg="#1e1e1e")
        diagram_preview_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        diagram_controls = tk.Frame(diagram_preview_frame, bg="#1e1e1e")
        diagram_controls.pack(fill=tk.X, pady=(0, 3))

        tk.Checkbutton(
            diagram_controls,
            text="Nazwa akordu",
            variable=self.diagram_show_name_var,
            command=self.draw_chord_diagram,
            bg="#1e1e1e",
            fg="white",
            activebackground="#1e1e1e",
            activeforeground="white",
            selectcolor="#2d2d2d",
            highlightthickness=0,
            font=("Arial", 9)
        ).pack(side=tk.LEFT, padx=(0, 5))

        self.diagram_fingers_check = tk.Checkbutton(
            diagram_controls,
            text="Numery palców",
            variable=self.diagram_show_fingers_var,
            command=self.draw_chord_diagram,
            bg="#1e1e1e",
            fg="white",
            activebackground="#1e1e1e",
            activeforeground="white",
            selectcolor="#2d2d2d",
            highlightthickness=0,
            font=("Arial", 9)
        )
        self.diagram_fingers_check.pack(side=tk.LEFT, padx=5)

        tk.Label(
            diagram_controls,
            text="Obrót:",
            fg="white",
            bg="#1e1e1e",
            font=("Arial", 9)
        ).pack(side=tk.LEFT, padx=(8, 3))
        rotation_combo = ttk.Combobox(
            diagram_controls,
            textvariable=self.diagram_rotation_var,
            values=("0°", "90° w lewo", "180°"),
            state="readonly",
            width=12
        )
        rotation_combo.pack(side=tk.LEFT)
        rotation_combo.bind("<<ComboboxSelected>>", self.on_diagram_rotation_change)

        self.diagram_canvas = tk.Canvas(
            diagram_preview_frame,
            bg="#1e1e1e",
            height=230,
            highlightthickness=0
        )
        self.diagram_canvas.pack(fill=tk.BOTH, expand=True)
        self.diagram_canvas.bind(
            "<Configure>",
            lambda event: self.draw_chord_diagram()
        )

        self.update_chord_editor()
        self.draw_view()
        self.on_diagram_rotation_change()

    def on_diagram_chord_select(self, event=None):
        selected = self.diagram_chord_list.curselection()
        if not selected:
            return
        chord_index = self.diagram_chord_index
        if (
            not 0 <= chord_index < len(self.chords)
            or not self.chords[chord_index].strip()
        ):
            self.diagram_chord_list.selection_clear(0, tk.END)
            self.selected_diagram_chord = None
            self.draw_chord_diagram()
            return

        self.selected_diagram_chord = self.diagram_chord_list.get(selected[0])
        if not self.syncing_diagram_selection:
            self.diagram_overrides[chord_index] = self.selected_diagram_chord
        self.draw_chord_diagram()

    def on_diagram_rotation_change(self, event=None):
        rotated = self.diagram_rotation_var.get() != "0°"
        if rotated:
            self.diagram_show_fingers_var.set(False)
        self.diagram_fingers_check.config(state="disabled" if rotated else "normal")
        self.draw_chord_diagram()

    @staticmethod
    def get_major_diagram_fallback(chord_name):
        root_match = re.match(r"^([A-G][#b]?)", chord_name)
        major_chord = root_match.group(1) if root_match else None
        return major_chord if major_chord in CHORD_DATABASE else None

    def sync_diagram_to_chord(self, chord_name, chord_index=None):
        """Synchronizuje diagram z akordem lub ręcznym wyborem zapisanym dla beatu."""
        if not hasattr(self, "diagram_chord_list"):
            return

        if chord_index is None:
            chord_index = self.current_step
        self.diagram_chord_index = chord_index

        if not chord_name or not chord_name.strip():
            self.selected_diagram_chord = None
            self.diagram_chord_list.selection_clear(0, tk.END)
            self.draw_chord_diagram()
            return

        original_chord_name = chord_name
        manual_override = self.diagram_overrides.get(chord_index)
        if manual_override is not None:
            diagram_chord = manual_override
        elif original_chord_name in CHORD_DATABASE:
            diagram_chord = original_chord_name
        else:
            major_chord = self.get_major_diagram_fallback(original_chord_name)
            if major_chord in CHORD_DATABASE:
                diagram_chord = major_chord
            else:
                diagram_chord = None

        if diagram_chord is None:
            self.selected_diagram_chord = None
            self.diagram_chord_list.selection_clear(0, tk.END)
            self.draw_chord_diagram()
            return

        chord_names = list(CHORD_DATABASE)
        diagram_index = chord_names.index(diagram_chord)
        self.syncing_diagram_selection = True
        try:
            self.diagram_chord_list.selection_clear(0, tk.END)
            self.diagram_chord_list.selection_set(diagram_index)
            self.diagram_chord_list.see(diagram_index)
        finally:
            self.syncing_diagram_selection = False

        if self.selected_diagram_chord != diagram_chord:
            self.selected_diagram_chord = diagram_chord
            self.draw_chord_diagram()

    def draw_chord_diagram(self):
        """Rysuje wybrany diagram z wbudowanej bazy na płótnie GUI."""
        if not hasattr(self, "diagram_canvas"):
            return

        image = RotatedChordDiagramApp.generate_pil_image(
            self.selected_diagram_chord,
            show_name=self.diagram_show_name_var.get(),
            show_fingers=(
                self.diagram_show_fingers_var.get()
                and self.diagram_rotation_var.get() == "0°"
            ),
            rotation={
                "90° w lewo": 90,
                "180°": 180
            }.get(self.diagram_rotation_var.get(), 0)
        )

        canvas_width = max(1, self.diagram_canvas.winfo_width())
        canvas_height = max(1, self.diagram_canvas.winfo_height())
        preview = image.copy()
        preview.thumbnail(
            (max(1, canvas_width - 20), max(1, canvas_height - 10)),
            Image.Resampling.LANCZOS
        )

        self.diagram_image = ImageTk.PhotoImage(preview)
        self.diagram_canvas.delete("all")
        self.diagram_canvas.create_image(
            canvas_width // 2,
            canvas_height // 2,
            image=self.diagram_image,
            anchor="center"
        )

    def update_chord_editor(self):
        """Usuwa widoczne pola wyboru; akordy wybiera się prawym przyciskiem na beacie."""
        if not hasattr(self, "chord_editor_frame"):
            return

        for widget in self.chord_editor_frame.winfo_children():
            widget.destroy()
        self.chord_editor_vars = []

        measure_count = max(1, len(self.chords) // self.beats_per_measure)
        self.measure_index = min(max(self.measure_index, 0), measure_count - 1)
        self.measure_label.config(text=f"Takt {self.measure_index + 1} / {measure_count}")

        self.update_measure_action_states()

    def update_measure_action_states(self):
        """Aktywuje kopiowanie tylko wtedy, gdy są źródła i puste takty docelowe."""
        selected_count = int(self.copy_measure_count_var.get())
        current_start = self.measure_index * self.beats_per_measure
        current_has_chords = any(
            chord.strip()
            for chord in self.chords[current_start:current_start + self.beats_per_measure]
        )

        self.copy_measures_btn.config(
            state="normal" if self.can_copy_recent_measures(selected_count) else "disabled"
        )
        self.clear_measure_btn.config(
            state="normal" if current_has_chords else "disabled"
        )

    def can_copy_recent_measures(self, count):
        """Sprawdza, czy ostatnie takty można skopiować do kolejnych pustych."""
        if count not in (1, 2, 4, 8):
            return False

        measure_count = len(self.chords) // self.beats_per_measure

        def measure_is_empty(measure_index):
            start = measure_index * self.beats_per_measure
            return not any(
                chord.strip()
                for chord in self.chords[start:start + self.beats_per_measure]
            )

        last_filled = next(
            (
                index for index in range(measure_count - 1, -1, -1)
                if not measure_is_empty(index)
            ),
            -1
        )
        source_start = last_filled - count + 1
        target_start = last_filled + 1
        if source_start < 0:
            return False

        return all(
            not measure_is_empty(index)
            for index in range(source_start, last_filled + 1)
        )

    def on_measure_mousewheel(self, event):
        """Przewija takt na podstawie kierunku obrotu rolki myszy."""
        if self.is_playing or self.is_animating or self.is_measure_animating:
            return "break"
        if event.delta > 0:
            self.previous_measure()
        elif event.delta < 0:
            self.next_measure()
        return "break"

    def set_chord(self, chord_index, chord_name, var=None, menu_button=None):
        """Zapisuje wybrany akord w liście beatów i odświeża podgląd."""
        if var is not None:
            var.set(chord_name)
        previous_chord = self.chords[chord_index]
        if chord_name != previous_chord:
            self.diagram_overrides.pop(chord_index, None)
        self.chords[chord_index] = chord_name
        if menu_button is not None:
            menu_button.config(text=chord_name if chord_name else "-")
        self.sync_diagram_to_chord(chord_name, chord_index)
        self.update_measure_action_states()
        self.draw_view()

    def select_beat(self, event):
        """Aktywuje kliknięty beat w dowolnym widocznym takcie."""
        if self.is_measure_animating or self.is_animating:
            return

        bpm_count = self.beats_per_measure
        current_measure_index = self.current_step // bpm_count
        measure_count = len(self.chords) // bpm_count

        for measure_offset, tile_size, gap, y in self.get_visible_measure_rows(current_measure_index):
            measure_index = current_measure_index + measure_offset
            if not 0 <= measure_index < measure_count or not y <= event.y <= y + tile_size:
                continue

            start_x = self.get_row_start_x(tile_size, gap)
            for beat_index in range(bpm_count):
                x1 = start_x + beat_index * (tile_size + gap)
                x2 = x1 + tile_size
                if x1 <= event.x <= x2:
                    self.measure_index = measure_index
                    self.current_step = measure_index * bpm_count + beat_index
                    self.update_chord_editor()
                    self.sync_diagram_to_chord(
                        self.chords[self.current_step],
                        self.current_step
                    )
                    self.draw_view()
                    return

    def open_beat_chord_menu(self, event):
        """Otwiera menu akordów po prawym kliknięciu beatu w aktualnym takcie."""
        bpm_count = self.beats_per_measure
        start_x = self.get_row_start_x(self.top_tile_size, self.top_gap)

        if self.measure_index > 0:
            history_tile = int(self.bottom_tile_size * 0.70)
            current_y = 24 + history_tile + 18
        else:
            history_tile = int(self.bottom_tile_size * 0.70)
            current_y = 24 + history_tile + 18

        if event.y < current_y or event.y > current_y + self.top_tile_size:
            return

        for beat_index in range(bpm_count):
            x1 = start_x + beat_index * (self.top_tile_size + self.top_gap)
            x2 = x1 + self.top_tile_size
            if x1 <= event.x <= x2:
                chord_index = self.measure_index * bpm_count + beat_index
                chord_menu = tk.Menu(
                    self.canvas,
                    tearoff=False,
                    bg="#2d2d2d",
                    fg="white",
                    activebackground="#444444",
                    activeforeground="white"
                )
                chord_menu.add_command(
                    label="- (pusty)",
                    command=lambda i=chord_index: self.set_chord(i, "")
                )
                chord_menu.add_separator()

                for root in self.chord_roots:
                    root_menu = tk.Menu(
                        chord_menu,
                        tearoff=False,
                        bg="#2d2d2d",
                        fg="white",
                        activebackground="#444444",
                        activeforeground="white"
                    )
                    root_menu.add_command(
                        label=root,
                        command=lambda i=chord_index, r=root: self.set_chord(i, r)
                    )
                    root_menu.add_separator()

                    for suffix in self.chord_suffixes:
                        if suffix:
                            chord_name = root + suffix
                            root_menu.add_command(
                                label=chord_name,
                                command=lambda i=chord_index, c=chord_name: self.set_chord(i, c)
                            )

                    chord_menu.add_cascade(label=root, menu=root_menu)

                chord_menu.tk_popup(event.x_root, event.y_root)
                return

    def previous_measure(self):
        if self.is_measure_animating:
            return

        measure_count = len(self.chords) // self.beats_per_measure
        if self.measure_index > 0:
            self.measure_index -= 1
        elif self.measure_rotation_var.get():
            self.measure_index = measure_count - 1
        else:
            return

        self.animate_measure_change(direction=1)

    def next_measure(self):
        if self.is_measure_animating:
            return

        measure_count = len(self.chords) // self.beats_per_measure
        if self.measure_index < measure_count - 1:
            self.measure_index += 1
        elif self.measure_rotation_var.get():
            self.measure_index = 0
        else:
            return

        self.animate_measure_change(direction=-1)

    def animate_measure_change(self, direction, steps=10):
        """Przesuwa linie taktów w górę lub w dół podczas zmiany taktu."""
        self.is_measure_animating = True
        self.measure_anim_direction = direction
        self.current_step = self.measure_index * self.beats_per_measure
        self.update_chord_editor()
        self.sync_diagram_to_chord(self.chords[self.current_step])

        def animate_step(step_index):
            progress = step_index / steps
            self.draw_view(anim_progress=progress)
            if step_index < steps:
                self.root.after(25, lambda: animate_step(step_index + 1))
            else:
                self.measure_anim_direction = 0
                self.is_measure_animating = False
                self.draw_view(0.0)

        animate_step(1)

    def add_measure(self):
        self.chords.extend([""] * self.beats_per_measure)
        self.measure_index = len(self.chords) // self.beats_per_measure - 1
        self.update_chord_editor()
        self.status_label.config(text="Dodano nowy takt.", fg="#00FF00")

    def copy_recent_measures(self, count):
        """Kopiuje ostatnie wypełnione takty do kolejnych pustych taktów."""
        if not self.can_copy_recent_measures(count):
            return

        measure_count = len(self.chords) // self.beats_per_measure
        last_filled = next(
            (
                index for index in range(measure_count - 1, -1, -1)
                if any(
                    chord.strip()
                    for chord in self.chords[
                        index * self.beats_per_measure:
                        (index + 1) * self.beats_per_measure
                    ]
                )
            ),
            -1
        )

        source_start = last_filled - count + 1
        target_start = last_filled + 1

        required_beats = (target_start + count) * self.beats_per_measure
        if len(self.chords) < required_beats:
            self.chords.extend([""] * (required_beats - len(self.chords)))

        for offset in range(count):
            source_measure = source_start + offset
            target_measure = target_start + offset
            source_beat_start = source_measure * self.beats_per_measure
            target_beat_start = target_measure * self.beats_per_measure

            for beat_offset in range(self.beats_per_measure):
                source_index = source_beat_start + beat_offset
                target_index = target_beat_start + beat_offset
                self.chords[target_index] = self.chords[source_index]
                self.diagram_overrides.pop(target_index, None)
                if source_index in self.diagram_overrides:
                    self.diagram_overrides[target_index] = self.diagram_overrides[source_index]

        self.measure_index = target_start
        self.current_step = target_start * self.beats_per_measure
        self.update_chord_editor()
        self.draw_view()
        self.sync_diagram_to_chord(self.chords[self.current_step])
        self.status_label.config(
            text=f"Skopiowano {count} {'takt' if count == 1 else 'takty'}.",
            fg="#00FF00"
        )

    def clear_current_measure(self):
        """Czyści akordy i ręczne diagramy w aktualnym takcie."""
        beat_start = self.measure_index * self.beats_per_measure
        for beat_offset in range(self.beats_per_measure):
            beat_index = beat_start + beat_offset
            self.chords[beat_index] = ""
            self.diagram_overrides.pop(beat_index, None)

        self.update_chord_editor()
        self.draw_view()
        self.sync_diagram_to_chord(self.chords[self.current_step])
        self.status_label.config(text="Wyczyszczono aktualny takt.", fg="#00FF00")

    def remove_measure(self):
        measure_count = len(self.chords) // self.beats_per_measure
        if measure_count <= 1:
            self.status_label.config(text="Musi pozostać co najmniej jeden takt.", fg="#FFC107")
            return

        del self.chords[-self.beats_per_measure:]
        for beat_index in range(len(self.chords), len(self.chords) + self.beats_per_measure):
            self.diagram_overrides.pop(beat_index, None)
        self.measure_index = min(self.measure_index, len(self.chords) // self.beats_per_measure - 1)
        if self.current_step >= len(self.chords):
            self.current_step = len(self.chords) - 1
        self.update_chord_editor()
        self.draw_view()
        self.status_label.config(text="Usunięto ostatni takt.", fg="#00FF00")

    def split_chord(self, chord_str):
        """Parsuje nazwę akordu na podstawę (góra) i modyfikację (dół)."""
        chord_str = chord_str.strip()
        if not chord_str:
            return "", "", "", False

        # Obsługa akordów z modyfikacjami alterowanymi np. B7b5, C7#9, Gadd9, F#m7b5
        match_alt = re.match(r"^([A-G][#b]?(?:m|maj|dim|aug|sus)?[0-9]*)([\#b][0-9]+|add[0-9]+)$", chord_str, re.IGNORECASE)
        if match_alt:
            base, extension = match_alt.groups()
            return base, "", extension, False

        # Obsługa prostych cyfr pisanych w jednej linii np. E5, B7
        match_inline = re.match(r"^([A-G][#b]?)([57])$", chord_str)
        if match_inline:
            root, num = match_inline.groups()
            return root, num, "", True

        # Obsługa akordów maj7
        match_maj = re.match(r"^([A-G][#b]?)(maj7|Maj7|MAJ7)(.*)$", chord_str)
        if match_maj:
            root, ext1, ext2 = match_maj.groups()
            return root, "", ext1 + ext2, False

        # Domyślne rozbijanie akordu na dźwięk podstawowy i rozszerzenie
        match = re.match(r"^([A-G][#b]?(?:m7|m|M)?)(.*)$", chord_str)
        if match:
            root_note, extension = match.groups()
            return root_note, "", extension, False

        return chord_str, "", "", False

    def get_font(self, size):
        """Pomocnicza funkcja pobierająca czcionkę TrueType dla biblioteki PIL."""
        try:
            return ImageFont.truetype("arialbd.ttf", size)
        except OSError:
            try:
                return ImageFont.truetype("arial.ttf", size)
            except OSError:
                return ImageFont.load_default()

    def draw_chord_text(self, center_x, center_y, chord_name, tile_size, fill_color, target="canvas", draw_obj=None):
        """Rysuje sformatowany tekst akordu na Canvasie lub PIL."""
        root_note, inline_num, extension, is_inline = self.split_chord(chord_name)

        if is_inline and inline_num:
            root_font_size = int(tile_size * 0.52)
            num_font_size = int(root_font_size * 0.80)
            spacing = int(tile_size * 0.12)

            root_w = len(root_note) * (root_font_size * 0.60)
            num_w = len(inline_num) * (num_font_size * 0.60)
            total_w = root_w + spacing + num_w

            start_x = center_x - (total_w / 2)
            root_x = start_x + (root_w / 2)
            num_x = start_x + root_w + spacing + (num_w / 2)
            num_y = center_y + (root_font_size - num_font_size) / 3.5

            if target == "canvas":
                self.canvas.create_text(root_x, center_y, text=root_note, fill=fill_color, font=("Arial", root_font_size, "bold"), anchor="center")
                self.canvas.create_text(num_x, num_y, text=inline_num, fill=fill_color, font=("Arial", num_font_size, "bold"), anchor="center")
            else:
                f_root = self.get_font(root_font_size)
                f_num = self.get_font(num_font_size)
                draw_obj.text((root_x, center_y), root_note, fill=fill_color, font=f_root, anchor="mm")
                draw_obj.text((num_x, num_y), inline_num, fill=fill_color, font=f_num, anchor="mm")

        elif extension:
            length = len(root_note)
            if length <= 2:
                root_font_size = int(tile_size * 0.42)
            elif length == 3:
                root_font_size = int(tile_size * 0.35)
            else:
                root_font_size = int(tile_size * 0.28)

            ext_font_size = int(tile_size * 0.28)
            root_y = center_y - (tile_size * 0.16)
            ext_y = center_y + (tile_size * 0.24)

            if target == "canvas":
                self.canvas.create_text(center_x, root_y, text=root_note, fill=fill_color, font=("Arial", root_font_size, "bold"))
                self.canvas.create_text(center_x, ext_y, text=extension, fill=fill_color, font=("Arial", ext_font_size, "bold"))
            else:
                f_root = self.get_font(root_font_size)
                f_ext = self.get_font(ext_font_size)
                draw_obj.text((center_x, root_y), root_note, fill=fill_color, font=f_root, anchor="mm")
                draw_obj.text((center_x, ext_y), extension, fill=fill_color, font=f_ext, anchor="mm")
        
        else:
            length = len(root_note)
            if length == 1:
                font_size = int(tile_size * 0.68)
            elif length == 2:
                font_size = int(tile_size * 0.45)
            else:
                font_size = int(tile_size * 0.33)

            if target == "canvas":
                self.canvas.create_text(center_x, center_y, text=root_note, fill=fill_color, font=("Arial", font_size, "bold"))
            else:
                f_main = self.get_font(font_size)
                draw_obj.text((center_x, center_y), root_note, fill=fill_color, font=f_main, anchor="mm")

    def draw_missing_chord_warning(
        self,
        center_x,
        tile_y,
        tile_size,
        chord_name,
        chord_index,
        is_current_measure,
        target="canvas",
        draw_obj=None
    ):
        if (
            not is_current_measure
            or chord_index in self.diagram_overrides
            or not chord_name.strip()
            or chord_name in CHORD_DATABASE
        ):
            return

        font_size = max(6, min(9, int(tile_size * 0.1)))
        warning_y = tile_y + tile_size - 2
        if target == "canvas":
            self.canvas.create_text(
                center_x,
                warning_y,
                text="brak gryfu",
                fill="#FFC107",
                font=("Arial", font_size, "bold"),
                anchor="s"
            )
        else:
            draw_obj.text(
                (center_x, warning_y),
                "brak gryfu",
                fill="#FFC107",
                font=self.get_font(font_size),
                anchor="ms"
            )

    def get_row_start_x(self, tile_size, gap):
        """Oblicza pozycję początkową X na podstawie dynamicznej liczby kafelków na takt."""
        bpm_count = self.beats_per_measure
        total_row_width = bpm_count * tile_size + (bpm_count - 1) * gap
        return (self.canvas_width - total_row_width) / 2

    def get_visible_measure_rows(self, current_measure_index):
        """Zwraca widoczne takty wraz z rozmiarem i pozycją każdego rzędu."""
        history_tile = int(self.bottom_tile_size * 0.70)
        history_gap = int(self.bottom_gap * 0.70)
        future_tile = int(self.bottom_tile_size * 0.70)
        future_gap = int(self.bottom_gap * 0.70)
        current_y = 24 + history_tile + 18

        if current_measure_index > 0:
            next_y = current_y + self.top_tile_size + 18
            future_y = next_y + self.bottom_tile_size + 18
            return [
                (-1, history_tile, history_gap, 24),
                (0, self.top_tile_size, self.top_gap, current_y),
                (1, self.bottom_tile_size, self.bottom_gap, next_y),
                (2, future_tile, future_gap, future_y),
            ]

        next_y = current_y + self.top_tile_size + 18
        third_y = next_y + self.bottom_tile_size + 18
        fourth_y = third_y + future_tile + 18
        return [
            (0, self.top_tile_size, self.top_gap, current_y),
            (1, self.bottom_tile_size, self.bottom_gap, next_y),
            (2, future_tile, future_gap, third_y),
            (3, future_tile, future_gap, fourth_y),
        ]

    def draw_view(self, anim_progress=0.0):
        """Wyświetla kafelki na płótnie Tkintera."""
        self.canvas.delete("all")

        bpm_count = self.beats_per_measure
        total_chords = len(self.chords)
        current_measure = (self.current_step // bpm_count) * bpm_count
        current_measure_index = current_measure // bpm_count
        beat_in_measure = self.current_step % bpm_count

        for measure_offset, tile_size, gap, y in self.get_visible_measure_rows(current_measure_index):
            measure_start = (current_measure_index + measure_offset) * bpm_count
            if measure_start < 0 or measure_start >= total_chords:
                continue
            measure_number = (measure_start // bpm_count) + 1
            start_x = self.get_row_start_x(tile_size, gap)

            self.canvas.create_text(
                max(8, start_x - (18 if measure_offset <= -1 or measure_offset >= 2 else 24)),
                y + tile_size / 2,
                text=str(measure_number),
                fill="#ffffff" if measure_offset == 0 else "#aaaaaa" if measure_offset == 1 else "#777777",
                font=("Arial", 12 if measure_offset == 0 else 9 if measure_offset <= -1 or measure_offset >= 2 else 10, "bold"),
                anchor="e"
            )

            for i in range(bpm_count):
                chord_idx = (measure_start + i) % total_chords
                chord_name = self.chords[chord_idx]
                x1 = start_x + i * (tile_size + gap)
                x2 = x1 + tile_size

                if measure_offset == 0 and i == beat_in_measure:
                    if self.is_preroll_phase:
                        bg_color, text_color, outline_color = "#888888", "#000000", "#aaaaaa"
                    else:
                        bg_color, text_color, outline_color = "#ffffff", "#000000", "#ffffff"
                elif measure_offset == 1:
                    bg_color, text_color, outline_color = "#2d2d2d", "#ffffff", "#444444"
                else:
                    bg_color, text_color, outline_color = "#252525", "#777777", "#333333"

                self.canvas.create_rectangle(x1, y, x2, y + tile_size, fill=bg_color, outline=outline_color, width=1 if measure_offset <= -1 or measure_offset >= 2 else 2)
                self.draw_chord_text((x1 + x2) / 2, y + tile_size / 2, chord_name, tile_size, text_color)
                self.draw_missing_chord_warning(
                    (x1 + x2) / 2,
                    y,
                    tile_size,
                    chord_name,
                    chord_idx,
                    measure_offset == 0
                )

    def get_export_diagram_image(self, chord_name):
        """Pobiera z cache proporcjonalny obraz diagramu dla klatek MP4."""
        rotation = {
            "90° w lewo": 90,
            "180°": 180
        }.get(self.diagram_rotation_var.get(), 0)
        show_name = self.diagram_show_name_var.get()
        show_fingers = self.diagram_show_fingers_var.get() and rotation == 0
        max_width = min(480, self.canvas_width - 30)
        max_height = 180
        cache_key = (chord_name, rotation, show_name, show_fingers, max_width, max_height)

        if cache_key not in self.export_diagram_cache:
            diagram = RotatedChordDiagramApp.generate_pil_image(
                chord_name,
                show_name=show_name,
                show_fingers=show_fingers,
                rotation=rotation
            )
            diagram.thumbnail(
                (max_width, max_height),
                Image.Resampling.LANCZOS
            )
            self.export_diagram_cache[cache_key] = diagram

        return self.export_diagram_cache[cache_key]

    def get_export_diagram_chord(self, step_index):
        """Podtrzymuje ostatni akord diagramu przez puste beaty w eksporcie."""
        if not 0 <= step_index < len(self.chords):
            return None

        current_measure = step_index // self.beats_per_measure
        measure_start = current_measure * self.beats_per_measure
        measure_end = measure_start + self.beats_per_measure
        current_measure_chords = self.chords[measure_start:measure_end]
        if not any(chord.strip() for chord in current_measure_chords):
            return None

        if step_index in self.diagram_overrides:
            return self.diagram_overrides[step_index]

        for measure_index in range(current_measure, -1, -1):
            start = measure_index * self.beats_per_measure
            end = min(start + self.beats_per_measure - 1, step_index)
            measure_chords = self.chords[start:start + self.beats_per_measure]
            if measure_index != current_measure and not any(
                chord.strip() for chord in measure_chords
            ):
                break

            for chord_index in range(end, start - 1, -1):
                if chord_index in self.diagram_overrides:
                    return self.diagram_overrides[chord_index]
                chord_name = self.chords[chord_index].strip()
                if chord_name:
                    return (
                        chord_name
                        if chord_name in CHORD_DATABASE
                        else self.get_major_diagram_fallback(chord_name) or chord_name
                    )
        return None

    def generate_direct_frame(self, anim_progress=0.0):
        """Generuje pojedynczą klatkę wideo za pomocą PIL dla eksportu MP4."""
        bpm_count = self.beats_per_measure
        total_chords = len(self.chords)
        current_measure = (self.current_step // bpm_count) * bpm_count
        export_active = getattr(self, "export_active", False)
        if export_active:
            next_measure = current_measure + bpm_count
            if next_measure >= total_chords:
                next_measure = None
            future_measure = (next_measure + bpm_count) if next_measure is not None else None
            if future_measure is not None and future_measure >= total_chords:
                future_measure = None
        else:
            next_measure = (current_measure + bpm_count) % total_chords
            future_measure = (next_measure + bpm_count) % total_chords
        beat_in_measure = self.current_step % bpm_count
        diagram_only = getattr(self, "export_diagram_only", False)

        line2_y = self.top_y + self.top_tile_size + 18
        diagram_y = line2_y + self.bottom_tile_size + 24
        diagram_crop_y = diagram_y
        diagram_max_height = 180
        include_diagram = self.export_diagram_active
        diagram_rotation = {
            "90° w lewo": 90,
            "180°": 180
        }.get(self.diagram_rotation_var.get(), 0)
        diagram_image_size = None
        diagram_bounds = None
        diagram_x = None
        if include_diagram:
            diagram_anchor = self.get_export_diagram_image(None)
            diagram_bounds = RotatedChordDiagramApp.get_fretboard_bounds(
                diagram_rotation,
                diagram_anchor.size
            )
            lower_row_width = (
                bpm_count * self.bottom_tile_size
                + (bpm_count - 1) * self.bottom_gap
            )
            if diagram_rotation == 90:
                diagram_scale = 1.0
            else:
                fretboard_width = diagram_bounds[2] - diagram_bounds[0]
                diagram_scale = lower_row_width / fretboard_width

            diagram_image_size = (
                round(diagram_anchor.width * diagram_scale),
                round(diagram_anchor.height * diagram_scale)
            )
            if diagram_anchor.size != diagram_image_size:
                diagram_anchor = diagram_anchor.resize(
                    diagram_image_size,
                    Image.Resampling.LANCZOS
                )
            diagram_bounds = RotatedChordDiagramApp.get_fretboard_bounds(
                diagram_rotation,
                diagram_image_size
            )
            fret_step_height = (
                diagram_image_size[1] * 400 / 600 / 7
                if diagram_rotation == 90
                else diagram_image_size[1] * 160 / 300 / 5
            )
            diagram_y = round(
                line2_y
                + self.bottom_tile_size
                + fret_step_height
                - diagram_bounds[1]
            )
            lower_row_start_x = self.get_row_start_x(
                self.bottom_tile_size,
                self.bottom_gap
            )
            if diagram_rotation == 90:
                diagram_x = round(
                    lower_row_start_x
                    + (lower_row_width - (diagram_bounds[2] - diagram_bounds[0])) / 2
                    - diagram_bounds[0]
                )
            else:
                diagram_x = round(lower_row_start_x - diagram_bounds[0])
            diagram_crop_y = diagram_y
            diagram_max_height = diagram_image_size[1]

        frame_height = self.canvas_height
        if include_diagram:
            frame_height = max(frame_height, diagram_y + diagram_max_height + 15)

        img = Image.new("RGB", (self.canvas_width, frame_height), "#1e1e1e")
        draw = ImageDraw.Draw(img)

        if not diagram_only and not self.is_animating:
            start_x = self.get_row_start_x(self.top_tile_size, self.top_gap)
            for i in range(bpm_count):
                chord_idx = (current_measure + i) % total_chords
                chord_name = self.chords[chord_idx]
                x1 = start_x + i * (self.top_tile_size + self.top_gap)
                x2 = x1 + self.top_tile_size

                if i == beat_in_measure:
                    bg_color, text_color, outline_color = (
                        ("#888888", "#000000", "#aaaaaa")
                        if self.is_preroll_phase
                        else ("#ffffff", "#000000", "#ffffff")
                    )
                else:
                    bg_color, text_color, outline_color = "#2d2d2d", "#ffffff", "#444444"

                draw.rectangle([x1, self.top_y, x2, self.top_y + self.top_tile_size], fill=bg_color, outline=outline_color, width=2)
                self.draw_chord_text((x1 + x2) / 2, self.top_y + self.top_tile_size / 2, chord_name, self.top_tile_size, text_color, target="pil", draw_obj=draw)
                self.draw_missing_chord_warning(
                    (x1 + x2) / 2,
                    self.top_y,
                    self.top_tile_size,
                    chord_name,
                    current_measure + i,
                    True,
                    target="pil",
                    draw_obj=draw
                )

        moving_tile_size = self.bottom_tile_size + (self.top_tile_size - self.bottom_tile_size) * anim_progress
        moving_gap = self.bottom_gap + (self.top_gap - self.bottom_gap) * anim_progress
        moving_y = line2_y - (line2_y - self.top_y) * anim_progress
        moving_start_x = self.get_row_start_x(moving_tile_size, moving_gap)

        if not diagram_only and next_measure is not None:
            for i in range(bpm_count):
                chord_idx = next_measure + i
                chord_name = self.chords[chord_idx]
                x1 = moving_start_x + i * (moving_tile_size + moving_gap)
                x2 = x1 + moving_tile_size
                bg_color = "#252525" if anim_progress < 0.5 else "#2d2d2d"
                text_color = "#aaaaaa" if anim_progress < 0.5 else "#ffffff"

                draw.rectangle([x1, moving_y, x2, moving_y + moving_tile_size], fill=bg_color, outline="#444444", width=2)
                self.draw_chord_text((x1 + x2) / 2, moving_y + moving_tile_size / 2, chord_name, moving_tile_size, text_color, target="pil", draw_obj=draw)
                self.draw_missing_chord_warning(
                    (x1 + x2) / 2,
                    moving_y,
                    moving_tile_size,
                    chord_name,
                    chord_idx,
                    True,
                    target="pil",
                    draw_obj=draw
                )

        if not diagram_only and anim_progress > 0.0 and future_measure is not None:
            new_bottom_size = self.bottom_tile_size * anim_progress
            new_bottom_gap = self.bottom_gap * anim_progress
            new_bottom_y = line2_y + (1 - anim_progress) * 20
            new_bottom_start_x = self.get_row_start_x(new_bottom_size, new_bottom_gap)

            for i in range(bpm_count):
                chord_idx = future_measure + i
                chord_name = self.chords[chord_idx]
                x1 = new_bottom_start_x + i * (new_bottom_size + new_bottom_gap)
                x2 = x1 + new_bottom_size

                if new_bottom_size > 15:
                    draw.rectangle([x1, new_bottom_y, x2, new_bottom_y + new_bottom_size], fill="#252525", outline="#333333", width=1)
                    self.draw_chord_text((x1 + x2) / 2, new_bottom_y + new_bottom_size / 2, chord_name, new_bottom_size, "#777777", target="pil", draw_obj=draw)

        if include_diagram:
            diagram_step = self.current_step
            if self.is_animating and anim_progress >= 1.0 and next_measure is not None:
                diagram_step = next_measure

            chord_name = self.get_export_diagram_chord(diagram_step)
            diagram_image = self.get_export_diagram_image(chord_name)
            if diagram_image.size != diagram_image_size:
                diagram_image = diagram_image.resize(
                    diagram_image_size,
                    Image.Resampling.LANCZOS
                )
            img.paste(diagram_image, (diagram_x, diagram_y), diagram_image)

        # Kadrowanie
        margin = 15
        top_row_width = bpm_count * self.top_tile_size + (bpm_count - 1) * self.top_gap
        top_start_x = (self.canvas_width - top_row_width) / 2

        crop_x1 = max(0, int(top_start_x - margin))
        crop_x2 = min(self.canvas_width, int(top_start_x + top_row_width + margin))
        if diagram_only:
            crop_y1 = max(0, int(diagram_y - margin))
            crop_y2 = min(img.height, int(diagram_crop_y + diagram_max_height + margin))
        else:
            crop_y1 = max(0, int(self.top_y - margin))
        if not diagram_only and include_diagram:
            crop_y2 = min(img.height, int(diagram_crop_y + diagram_max_height + margin))
        elif not diagram_only:
            crop_y2 = min(self.canvas_height, int(line2_y + self.bottom_tile_size + margin))

        cropped_img = img.crop((crop_x1, crop_y1, crop_x2, crop_y2))

        w, h = cropped_img.size
        if w % 2 != 0 or h % 2 != 0:
            cropped_img = cropped_img.resize((w + (w % 2), h + (h % 2)))

        return cv2.cvtColor(np.array(cropped_img), cv2.COLOR_RGB2BGR)

    def animate_row_shift(self, interval_ms, steps=10):
        """Obsługa animacji przejścia rzędów."""
        anim_duration = int(interval_ms * 0.4)
        delay = max(anim_duration // steps, 1)

        def step_anim(i):
            progress = i / steps
            self.draw_view(anim_progress=progress)
            if i < steps:
                self.root.after(delay, lambda: step_anim(i + 1))
            else:
                self.current_step = (self.current_step + 1) % len(self.chords)
                self.is_animating = False
                self.sync_diagram_to_chord(self.chords[self.current_step])
                self.draw_view(0.0)

        step_anim(1)

    def run_preroll(self):
        """Pomocnicza funkcja realizująca szary przedtakt przed rozpoczęciem taktowania."""
        self.is_preroll_phase = False
        self.draw_view()
        
        try:
            self.bpm = int(self.bpm_entry.get())
        except ValueError:
            self.bpm = 120

        base_interval = int((60 / self.bpm) * 1000)
        self.after_id = self.root.after(base_interval, self.tick)

    def tick(self):
        """Główny zegar sterujący odtwarzaniem w czasie rzeczywistym w podglądzie Tkinter."""
        if not self.is_playing:
            return

        try:
            self.bpm = int(self.bpm_entry.get())
        except ValueError:
            self.bpm = 120

        base_interval = int((60 / self.bpm) * 1000)
        
        bpm_count = self.beats_per_measure
        beat_in_measure = self.current_step % bpm_count

        # Zmiana rzędu następuje na OSTATNIM uderzeniu w danym takcie
        if beat_in_measure == (bpm_count - 1):
            self.is_animating = True
            self.animate_row_shift(base_interval)
        else:
            self.current_step = (self.current_step + 1) % len(self.chords)
            self.sync_diagram_to_chord(self.chords[self.current_step])
            self.draw_view()

        self.after_id = self.root.after(base_interval, self.tick)

    def toggle_play(self):
        """Włącza lub wyłącza odtwarzanie wizualizacji."""
        if self.is_playing:
            self.is_playing = False
            self.start_btn.config(text="Start", bg="#4CAF50")
            if self.after_id:
                self.root.after_cancel(self.after_id)
        else:
            self.is_playing = True
            self.start_btn.config(text="Stop", bg="#f44336")

            try:
                self.bpm = int(self.bpm_entry.get())
            except ValueError:
                self.bpm = 120
            
            base_interval = int((60 / self.bpm) * 1000)

            if self.current_step == 0:
                self.is_preroll_phase = True
                self.draw_view()
                # Czas trwania szarego podglądu przedtaktu wynosi 2x czas uderzenia
                preroll_duration = int(base_interval * 2)
                self.after_id = self.root.after(preroll_duration, self.run_preroll)
            else:
                self.tick()

    def export_to_mp4(self):
        """Pętla generująca plik wideo MP4 z uwzględnieniem przedtaktu oraz wybranego metrum."""
        if self.is_playing:
            self.toggle_play()

        output_dir = filedialog.askdirectory(
            title="Wybierz folder do zapisania pliku MP4"
        )

        if not output_dir:
            return

        directory_name = os.path.basename(os.path.normpath(output_dir))
        separate_videos = self.export_separate_videos_var.get()
        if separate_videos:
            output_paths = {
                "measures": os.path.join(
                    output_dir, directory_name + "_MP4_takty.mp4"
                ),
                "diagram": os.path.join(
                    output_dir, directory_name + "_MP4_gryf.mp4"
                )
            }
            self.status_label.config(
                text="Generowanie dwóch zsynchronizowanych plików MP4...",
                fg="#FFC107"
            )
        else:
            output_paths = {
                "combined": os.path.join(
                    output_dir, directory_name + "_chord_visuals.mp4"
                )
            }
            self.status_label.config(text="Generowanie pliku MP4...", fg="#FFC107")
        self.root.update()

        fps = 30
        try:
            self.bpm = int(self.bpm_entry.get())
        except ValueError:
            self.bpm = 120

        beat_duration = 60.0 / self.bpm
        anim_ratio = 0.4
        anim_duration = beat_duration * anim_ratio
        
        frames_per_beat = int(fps * beat_duration)
        anim_frames = max(int(fps * anim_duration), 1)

        fourcc = cv2.VideoWriter_fourcc(*'mp4v')
        writers = {}
        self.export_diagram_only = False
        if separate_videos:
            self.export_diagram_active = False
            measures_sample = self.generate_direct_frame(0.0)
            self.export_diagram_active = True
            self.export_diagram_only = True
            diagram_sample = self.generate_direct_frame(0.0)
            self.export_diagram_only = False

            measures_height, measures_width = measures_sample.shape[:2]
            diagram_height, diagram_width = diagram_sample.shape[:2]
            if measures_width != diagram_width:
                messagebox.showerror(
                    "Błąd eksportu",
                    "Nie udało się uzyskać jednakowej szerokości obu plików MP4."
                )
                self.export_diagram_active = False
                return

            writers["measures"] = cv2.VideoWriter(
                output_paths["measures"],
                fourcc,
                fps,
                (measures_width, measures_height)
            )
            writers["diagram"] = cv2.VideoWriter(
                output_paths["diagram"],
                fourcc,
                fps,
                (diagram_width, diagram_height)
            )
        else:
            self.export_diagram_active = True
            sample_frame = self.generate_direct_frame(0.0)
            sample_height, sample_width = sample_frame.shape[:2]
            writers["combined"] = cv2.VideoWriter(
                output_paths["combined"],
                fourcc,
                fps,
                (sample_width, sample_height)
            )

        if not all(writer.isOpened() for writer in writers.values()):
            for writer in writers.values():
                writer.release()
            self.export_diagram_active = False
            self.export_diagram_only = False
            messagebox.showerror(
                "Błąd eksportu",
                "Nie udało się otworzyć pliku MP4 do zapisu."
            )
            return

        def write_frame_group(progress, repetitions):
            if separate_videos:
                self.export_diagram_active = False
                self.export_diagram_only = False
                measures_frame = self.generate_direct_frame(progress)
                self.export_diagram_active = True
                self.export_diagram_only = True
                diagram_frame = self.generate_direct_frame(progress)
                self.export_diagram_only = False
                if (
                    measures_frame.shape[1] != diagram_frame.shape[1]
                    or measures_frame.shape[1] != measures_width
                ):
                    raise RuntimeError("Rozmiary klatek eksportu MP4 nie są zgodne.")
                for _ in range(repetitions):
                    writers["measures"].write(measures_frame)
                    writers["diagram"].write(diagram_frame)
            else:
                self.export_diagram_active = True
                self.export_diagram_only = False
                frame = self.generate_direct_frame(progress)
                for _ in range(repetitions):
                    writers["combined"].write(frame)

        bpm_count = self.beats_per_measure
        last_filled_measure = -1
        for measure_index in range(len(self.chords) // bpm_count):
            measure_start = measure_index * bpm_count
            measure = self.chords[measure_start:measure_start + bpm_count]
            if any(chord.strip() for chord in measure):
                last_filled_measure = measure_index

        export_measure_count = last_filled_measure + 2
        if last_filled_measure < 0:
            export_measure_count = 1

        export_steps = export_measure_count * bpm_count
        original_chords = list(self.chords)
        self.chords = original_chords[:export_steps]
        if len(self.chords) < export_steps:
            self.chords.extend([""] * (export_steps - len(self.chords)))

        if last_filled_measure >= 0:
            blank_measure_start = (last_filled_measure + 1) * bpm_count
            for chord_index in range(blank_measure_start, export_steps):
                self.chords[chord_index] = ""

        total_steps = export_steps
        self.export_active = True
        self.current_step = 0

        # Przedtakt w pliku MP4 (szare tło przez 1.5x czas uderzenia)
        self.is_preroll_phase = True
        self.is_animating = False
        preroll_frames = int(frames_per_beat * 2)
        write_frame_group(0.0, preroll_frames)

        self.is_preroll_phase = False

        for step in range(total_steps):
            self.current_step = step
            beat_in_measure = step % bpm_count
            measure_index = step // bpm_count

            if beat_in_measure == (bpm_count - 1) and measure_index < export_measure_count - 1:
                static_frames = frames_per_beat - anim_frames
                self.is_animating = False
                write_frame_group(0.0, static_frames)

                self.is_animating = True
                for i in range(1, anim_frames + 1):
                    progress = i / anim_frames
                    write_frame_group(progress, 1)
            else:
                self.is_animating = False
                write_frame_group(0.0, frames_per_beat)

        for writer in writers.values():
            writer.release()
        self.is_animating = False
        self.is_preroll_phase = False
        self.export_active = False
        self.export_diagram_active = False
        self.export_diagram_only = False
        self.current_step = 0
        self.chords = original_chords
        self.draw_view(0.0)
        if separate_videos:
            self.status_label.config(
                text="Zapisano pliki: takty i zsynchronizowany gryf.",
                fg="#00FF00"
            )
        else:
            self.status_label.config(text="Pomyślnie wyeksportowano wideo z akordami!", fg="#00FF00")


# Guitar chord database and diagram renderer.
# Store the starting fret, muted/open frets, and finger numbers for each chord.
CHORD_DATABASE = {
    "A": (0, [-1, 0, 2, 2, 2, 0], [0, 0, 1, 2, 3, 0]),
    "A7": (0, [-1, 0, 2, 0, 2, 0], [0, 0, 1, 0, 3, 0]),
    "Amaj7": (0, [-1, 0, 2, 1, 2, 0], [0, 0, 2, 1, 3, 0]),
    "Asus2": (0, [-1, 0, 2, 2, 0, 0], [0, 0, 1, 2, 0, 0]),
    "Am": (0, [-1, 0, 2, 2, 1, 0], [0, 0, 2, 3, 1, 0]),
    "Am7": (0, [-1, 0, 2, 0, 1, 0], [0, 0, 2, 0, 1, 0]),

    "Bb": (0, [-1, 1, 3, 3, 1, 1], [0, 1, 2, 3, 1, 1]),

    "B": (0, [-1, 2, 4, 4, 4, 2], [0, 1, 2, 3, 4, 1]),
    "B7": (0, [-1, 2, 4, 2, 4, 2], [0, 1, 2, 1, 4, 1]),
    "B7b5": (0, [-1, 2, 3, 2, 0, -1], [0, 1, 3, 2, 0, 0]),
    "B7-1": (0, [-1, 2, 1, 2, 0, 2], [0, 2, 1, 3, 0, 4]),     
    "Bsus2": (0, [-1, 2, 4, 4, 2, 2], [0, 1, 3, 4, 1, 1]),    
    "Bm": (0, [-1, 2, 4, 4, 3, 2], [0, 1, 3, 4, 2, 1]),
    "Bm7": (0, [-1, 2, 4, 2, 3, 2], [0, 1, 3, 1, 2, 1]), 

    "C": (0, [-1, 3, 2, 0, 1, 0], [0, 3, 2, 0, 1, 0]), 
    "C7": (0, [-1, 3, 2, 3, 1, 0], [0, 3, 2, 4, 1, 0]),
    "Cmaj7": (0, [-1, 3, 2, 0, 0, 0], [0, 3, 2, 0, 0, 0]),
    "Cadd4": (0, [-1, 3, 2, 0, 1, 1], [0, 3, 2, 0, 1, 1]), 
    "Cadd5": (0, [-1, 3, 2, 0, 1, 3], [0, 3, 2, 0, 1, 4]), 
    "Cadd9": (0, [-1, 3, 2, 0, 3, 3], [0, 2, 1, 0, 3, 4]),
    "Csus2": (0, [-1, 3, 5, 5, 3, 3], [0, 1, 2, 3, 1, 1]),    
    "Cm": (0, [-1, 3, 5, 5, 4, 3], [0, 1, 3, 4, 2, 1]), 

    "C#": (0, [-1, 4, 6, 6, 6, 4], [0, 1, 2, 3, 4, 1]),   
    "C#sus2": (0, [-1, 4, 6, 6, 4, 4], [0, 1, 2, 3, 4, 1]),  
    "C#m": (0, [-1, 4, 6, 6, 5, 4], [0, 1, 2, 3, 4, 1]),    

    "D": (0, [-1, -1, 0, 2, 3, 2], [0, 0, 0, 1, 3, 2]),
    "D-bar": (0, [-1, 5, 7, 7, 5, 5], [0, 1, 3, 4, 2, 1]),       
    "Dsus4": (0, [-1, -1, 0, 2, 3, 3], [0, 0, 0, 1, 3, 4]),    
    "D7": (0, [-1, -1, 0, 2, 1, 2], [0, 0, 0, 2, 1, 3]),    
    "Dmaj7": (0, [-1, -1, 0, 2, 2, 2], [0, 0, 0, 1, 1, 1]),
    "Dm": (0, [-1, -1, 0, 2, 3, 1], [0, 0, 0, 2, 3, 1]),
    "Dm-bar": (0, [-1, 5, 7, 7, 6, 5], [0, 1, 3, 4, 2, 1]),   

    "D#": (6, [-1, 0, 2, 2, 2, 0], [0, 0, 2, 3, 4, 0]),   
    "D#m": (6, [-1, 0, 2, 2, 1, 0], [0, 0, 3, 4, 2, 0]),    

    "E": (0, [0, 2, 2, 1, 0, 0], [0, 2, 3, 1, 0, 0]),
    "E7": (0, [0, 2, 0, 1, 0, 0], [0, 2, 0, 1, 0, 0]),    
    "Em": (0, [0, 2, 2, 0, 0, 0], [0, 2, 3, 0, 0, 0]),
    "Em7": (0, [0, 2, 2, 0, 3, 3], [0, 1, 2, 0, 3, 4]),
    "Em7-1": (0, [0, 2, 2, 0, 3, 0], [0, 1, 2, 0, 3, 0]),    

    "F": (0, [1, 3, 3, 2, 1, 1], [1, 3, 4, 2, 1, 1]),
    "F7": (0, [-1, 3, 3, 2, 1, 0], [0, 3, 4, 2, 1, 0]),
    "Fm": (0, [1, 3, 3, 1, 1, 1], [1, 3, 4, 1, 1, 1]),
    "F#": (0, [2, 4, 4, 3, 2, 2], [1, 3, 4, 2, 1, 1]),
    "F#m": (0, [2, 4, 4, 2, 2, 2], [1, 3, 4, 1, 1, 1]),

    "G": (0, [3, 2, 0, 0, 0, 3], [2, 1, 0, 0, 0, 4]),
    "Gadd4": (0, [3, -1, -1, 0, 1, 3], [2, 0, 0, 0, 1, 4]),
    "Gadd5": (0, [3, 2, 0, 0, 3, 3], [2, 1, 0, 0, 3, 4]),
    "G-bar": (0, [3, 5, 5, 4, 3, 3], [1, 3, 4, 2, 1, 1]),
    "Gm": (0, [3, 5, 5, 3, 3, 3], [1, 3, 4, 1, 1, 1]),

    "G#": (4, [0, 2, 2, 1, 0, 0], [0, 2, 3, 1, 0, 0]),
    "G#m": (0, [-1, -1, 1, 1, 0, 0], [0, 0, 1, 2, 0, 0]),       

}

# Represent the complete Tkinter application and its diagram operations.
class RotatedChordDiagramApp:
    DIAGRAM_SIZE = (600, 300)
    FRETBOARD_BOUNDS = (80, 80, 480, 240)

    # Initialize the window, state variables, controls, and preview canvas.
    def __init__(self, root):
        self.root = root
        self.root.title("Masowy Generator Diagramów Akordów PNG")
        self.root.geometry("800x450")

        # Store each chord checkbox state in a separate Tkinter BooleanVar.
        self.chord_vars = {}
        # Select C as the initial preview chord.
        self.selected_preview_chord = "C"
        # Store the selected output and preview rotation.
        self.rotation_var = tk.StringVar(value="0°")

        # Create the main horizontal layout for the selection and preview panels.
        main_frame = ttk.Frame(root, padding=10)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Create the left panel containing the chord selection list.
        left_panel = ttk.LabelFrame(main_frame, text=" Wybierz akordy do eksportu ", padding=5)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))

        # Create controls for selecting or deselecting every chord.
        btn_select_frame = ttk.Frame(left_panel)
        btn_select_frame.pack(fill=tk.X, pady=(0, 5))
        
        ttk.Button(btn_select_frame, text="Wszystkie", width=9, command=self.select_all).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_select_frame, text="Brak", width=9, command=self.deselect_all).pack(side=tk.LEFT, padx=2)

        # Create a scrollable canvas for the chord checkbox list.
        scroll_canvas = tk.Canvas(left_panel, width=170, highlightthickness=0)
        scrollbar = ttk.Scrollbar(left_panel, orient="vertical", command=scroll_canvas.yview)
        self.scrollable_frame = ttk.Frame(scroll_canvas)

        # Update the scrollable area whenever the checkbox frame changes.
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: scroll_canvas.configure(scrollregion=scroll_canvas.bbox("all"))
        )

        scroll_canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        scroll_canvas.configure(yscrollcommand=scrollbar.set)

        scroll_canvas.pack(side=tk.LEFT, fill=tk.Y, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Generate one checkbox and preview label for every chord in the database.
        for chord in CHORD_DATABASE.keys():
            var = tk.BooleanVar(value=False)
            self.chord_vars[chord] = var
            
            row_frame = ttk.Frame(self.scrollable_frame)
            row_frame.pack(fill=tk.X, anchor="w", pady=1)

            chk = ttk.Checkbutton(row_frame, variable=var)
            chk.pack(side=tk.LEFT)

            # Bind the chord name to the preview update handler.
            lbl = ttk.Label(row_frame, text=chord, font=("Arial", 10, "bold"), cursor="hand2")
            lbl.pack(side=tk.LEFT, padx=5)
            lbl.bind("<Button-1>", lambda event, c=chord: self.preview_chord(c))

        # Create the right panel containing export controls and the preview.
        right_panel = ttk.Frame(main_frame)
        right_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        top_controls = ttk.Frame(right_panel)
        top_controls.pack(fill=tk.X, pady=(0, 10))

        # Add the option for displaying the chord name in exported PNG files.
        self.include_name_var = tk.BooleanVar(value=False)
        self.chk_name = ttk.Checkbutton(
            top_controls, 
            text="Nazwa akordu w pliku PNG", 
            variable=self.include_name_var,
            command=lambda: self.draw_chord(self.selected_preview_chord)
        )
        self.chk_name.pack(side=tk.LEFT, padx=5)

        # Add the option for displaying finger numbers.
        self.show_fingers_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            top_controls,
            text="Numery palców",
            variable=self.show_fingers_var,
            command=lambda: self.draw_chord(self.selected_preview_chord)
        ).pack(side=tk.LEFT, padx=5)

        # Add the diagram rotation selector.
        ttk.Label(top_controls, text="Obrót:").pack(side=tk.LEFT, padx=(10, 2))
        rotation_combo = ttk.Combobox(
            top_controls,
            textvariable=self.rotation_var,
            values=("0°", "90° w lewo", "180°"),
            state="readonly",
            width=14
        )
        rotation_combo.pack(side=tk.LEFT)
        rotation_combo.bind(
            "<<ComboboxSelected>>",
            lambda event: self.draw_chord(self.selected_preview_chord)
        )

        # Add the button that starts PNG export for selected chords.
        btn_export = ttk.Button(top_controls, text="Eksportuj zaznaczone PNG", command=self.export_selected_png)
        btn_export.pack(side=tk.RIGHT, padx=5)

        # Create the preview canvas and retain its generated Pillow image.
        self.canvas = tk.Canvas(right_panel, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.preview_image = None
        # Redraw the preview when the canvas size changes.
        self.canvas.bind(
            "<Configure>",
            lambda event: self.draw_chord(self.selected_preview_chord)
        )

        # Render the initial C chord preview.
        self.draw_chord(self.selected_preview_chord)

    # Select every chord checkbox.
    def select_all(self):
        for var in self.chord_vars.values():
            var.set(True)

    # Clear every chord checkbox.
    def deselect_all(self):
        for var in self.chord_vars.values():
            var.set(False)

    # Set the selected preview chord and redraw its diagram.
    def preview_chord(self, chord_name):
        self.selected_preview_chord = chord_name
        self.draw_chord(chord_name)

    # Convert the readable rotation label into Pillow's rotation value.
    def get_rotation(self):
        return {
            "90° w lewo": 90,
            "180°": 180
        }.get(self.rotation_var.get(), 0)

    # Calculate a fret position using the logarithmic scale of a real guitar.
    @staticmethod
    def fret_position(nut_x, width, fret_number, visible_frets):
        # Return the nut position for open strings and invalid negative values.
        if fret_number <= 0:
            return float(nut_x)

        lower_fret = int(fret_number)
        fraction = fret_number - lower_fret

        # Convert a fret number into a cumulative distance from the nut.
        def fret_distance(number):
            # The nut itself has no distance from the nut.
            if number <= 0:
                return 0.0
            semitone_fraction = (1.0 - (2.0 ** (-number / 12.0)))
            visible_fret_fraction = (1.0 - (2.0 ** (-visible_frets / 12.0)))
            return width * semitone_fraction / visible_fret_fraction

        lower_distance = fret_distance(lower_fret)
        upper_distance = fret_distance(lower_fret + 1) if fraction else lower_distance
        distance = lower_distance + (upper_distance - lower_distance) * fraction
        return nut_x - distance

    @staticmethod
    def get_fretboard_bounds(rotation=0, image_size=None):
        image_width, image_height = RotatedChordDiagramApp.DIAGRAM_SIZE
        left, top, right, bottom = RotatedChordDiagramApp.FRETBOARD_BOUNDS

        if rotation == 90:
            bounds = (top, image_width - right, bottom, image_width - left)
            image_width, image_height = image_height, image_width
        elif rotation == 180:
            bounds = (
                image_width - right,
                image_height - bottom,
                image_width - left,
                image_height - top
            )
        else:
            bounds = (left, top, right, bottom)

        if image_size is None:
            return bounds

        scale_x = image_size[0] / image_width
        scale_y = image_size[1] / image_height
        return (
            bounds[0] * scale_x,
            bounds[1] * scale_y,
            bounds[2] * scale_x,
            bounds[3] * scale_y
        )

    # Clear and redraw the selected chord on the Tkinter preview canvas.
    def draw_chord(self, chord_name):
        self.canvas.delete("all")

        # Stop drawing if the requested chord is not in the database.
        if chord_name not in CHORD_DATABASE:
            return

        image = self.generate_pil_image(
            chord_name,
            show_name=self.include_name_var.get(),
            show_fingers=self.show_fingers_var.get(),
            rotation=self.get_rotation()
        )

        # Read the available preview dimensions.
        canvas_width = max(1, self.canvas.winfo_width())
        canvas_height = max(1, self.canvas.winfo_height())
        # Scale the generated image to fit the canvas without cropping.
        preview = image.copy()
        preview.thumbnail(
            (max(1, canvas_width - 20), max(1, canvas_height - 20)),
            Image.Resampling.LANCZOS
        )

        # Convert the Pillow image for Tkinter and center it on the canvas.
        self.preview_image = ImageTk.PhotoImage(preview)
        self.canvas.create_image(
            canvas_width // 2,
            canvas_height // 2,
            image=self.preview_image,
            anchor="center"
        )

    # Generate a complete Pillow image for one chord.
    @staticmethod
    def generate_pil_image(chord_name, show_name=False, show_fingers=True, rotation=0):
        if chord_name in CHORD_DATABASE:
            start_fret, frets, fingers = CHORD_DATABASE[chord_name]
        else:
            start_fret, frets, fingers = 0, [-2] * 6, [0] * 6

        # Define drawing sizes for circles and text.
        circle_radius_png = 13
        finger_font_size_png = 16
        fret_label_font_size_png = 26

        # Create a transparent 600 x 300 pixel canvas.
        img_w, img_h = RotatedChordDiagramApp.DIAGRAM_SIZE
        image = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)

        # Define the diagram margins, neck size, and number of strings and frets.
        left, top, right, bottom = RotatedChordDiagramApp.FRETBOARD_BOUNDS
        margin_x, margin_y = left, top
        width, height = right - left, bottom - top
        num_strings, num_frets = 6, 7

        string_spacing = height / (num_strings - 1)
        nut_x = right

        # Use TrueType fonts when available, otherwise use Pillow's default font.
        try:
            font_title = ImageFont.truetype("arial.ttf", 26)
            font_bold = ImageFont.truetype("arialbd.ttf", finger_font_size_png)
            font_fret_num = ImageFont.truetype("arialbd.ttf", fret_label_font_size_png)
        except OSError:
            font_title = font_bold = font_fret_num = ImageFont.load_default()

        # Draw a thick nut at the beginning or a thin nut with its starting-fret number.
        if start_fret <= 1:
            draw.line([(nut_x, margin_y), (nut_x, margin_y + height)], fill=(255, 255, 255, 255), width=8)
        else:
            draw.line([(nut_x, margin_y), (nut_x, margin_y + height)], fill=(200, 200, 200, 255), width=2)
            draw.text((nut_x, margin_y - 20), str(start_fret), fill=(220, 220, 220, 255), font=font_fret_num, anchor="mm")

        # Draw each horizontal fret line using real-guitar spacing proportions.
        for i in range(1, num_frets + 1):
            x = RotatedChordDiagramApp.fret_position(nut_x, width, i, num_frets)
            draw.line([(x, margin_y), (x, margin_y + height)], fill=(150, 150, 150, 255), width=2)

        # Draw all six strings with identical thickness.
        for i in range(num_strings):
            y = margin_y + i * string_spacing
            draw.line([(margin_x, y), (nut_x, y)], fill=(220, 220, 220, 255), width=2)

        # Draw muted, open, and fretted-string markers.
        for i in range(num_strings):
            y = margin_y + i * string_spacing
            fret = frets[i]
            finger = fingers[i]

            if fret < -1:
                continue

            if show_name and fret in (-1, 0):
                continue

            # Draw X for a muted string.
            if fret == -1:
                draw.text((nut_x + 25, y), "X", fill=(255, 255, 255, 255), font=font_bold, anchor="mm")
            # Draw an open-string marker for fret zero.
            elif fret == 0:
                draw.ellipse([nut_x + 18, y - 6, nut_x + 30, y + 6], outline=(255, 255, 255, 255), width=2)
            # Draw a finger marker at the correctly spaced fret position.
            else:
                pos = fret - 0.5
                x = RotatedChordDiagramApp.fret_position(nut_x, width, pos, num_frets)
                r = circle_radius_png
                draw.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
                # Display the finger number inside the marker when enabled.
                if show_fingers and finger > 0:
                    draw.text((x, y), str(finger), fill=(0, 0, 0, 255), font=font_bold, anchor="mm")

        # Rotate the final image counterclockwise by 90 degrees when selected.
        if rotation == 90:
            image = image.transpose(Image.Transpose.ROTATE_90)
        # Rotate the final image upside down when selected.
        elif rotation == 180:
            image = image.transpose(Image.Transpose.ROTATE_180)

        if show_name and chord_name:
            fretboard_left, fretboard_top, fretboard_right, fretboard_bottom = (
                RotatedChordDiagramApp.get_fretboard_bounds(rotation, image.size)
            )
            if rotation == 90:
                name_position = (
                    round((fretboard_left + fretboard_right) / 2),
                    max(0, round(fretboard_top - 18))
                )
                name_anchor = "ms"
            else:
                name_position = (
                    max(0, round(fretboard_left - 18)),
                    round((fretboard_top + fretboard_bottom) / 2)
                )
                name_anchor = "rm"
            draw = ImageDraw.Draw(image)
            draw.text(
                name_position,
                chord_name,
                fill=(255, 255, 255, 255),
                font=font_title,
                anchor=name_anchor
            )

        return image

    # Export a PNG file for every currently selected chord.
    def export_selected_png(self):
        # Collect all chords whose checkbox is enabled.
        selected_chords = [chord for chord, var in self.chord_vars.items() if var.get()]

        # Warn the user if no chord has been selected.
        if not selected_chords:
            messagebox.showwarning("Brak wyboru", "Zaznacz co najmniej jeden akord do eksportu.")
            return

        # Ask the user to choose the destination folder.
        output_dir = filedialog.askdirectory(title="Wybierz folder do zapisu obrazów PNG")
        # Cancel export when no folder is selected.
        if not output_dir:
            return

        show_name = self.include_name_var.get()
        show_fingers = self.show_fingers_var.get()
        exported_count = 0

        # Generate and save one image for every selected chord.
        for chord in selected_chords:
            img = self.generate_pil_image(
                chord,
                show_name=show_name,
                show_fingers=show_fingers,
                rotation=self.get_rotation()
            )
            # Replace special filename characters with safe alternatives.
            safe_filename = chord.replace("#", "_sharp") + ".png"
            file_path = os.path.join(output_dir, safe_filename)
            img.save(file_path, "PNG")
            exported_count += 1

        # Inform the user how many PNG files were exported.
        messagebox.showinfo(
            "Eksport zakończony", 
            f"Pomyślnie wyeksportowano {exported_count} plik(ów) PNG do folderu:\n{output_dir}"
        )

if __name__ == "__main__":
    root = tk.Tk()
    app = ChordifyTwoRowPlayer(root)
    root.mainloop()