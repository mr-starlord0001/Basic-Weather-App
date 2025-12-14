"""
Advanced Weather App (Tkinter) using free APIs:
- Geocoding: Nominatim (OpenStreetMap) - no API key
- Weather: Open-Meteo (https://open-meteo.com) - no API key

Requires: requests, matplotlib
Run: python advanced_weather_app.py
"""

import requests
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, timedelta
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import math

# ---------------------------
# Helpers: geocode & weather
# ---------------------------

def geocode_place(place_query):
    """Return (lat, lon, name) using Open-Meteo Geocoding API (no key)."""
    url = "https://geocoding-api.open-meteo.com/v1/search"
    params = {
        "name": place_query,
        "count": 1,
        "language": "en",
        "format": "json"
    }
    r = requests.get(url, params=params, timeout=10)
    r.raise_for_status()
    data = r.json()

    if "results" not in data or len(data["results"]) == 0:
        raise ValueError("Location not found")

    item = data["results"][0]
    return item["latitude"], item["longitude"], item["name"]


def fetch_weather(lat, lon, timezone="auto"):
    """
    Fetch current weather + hourly temps + daily summary from Open-Meteo
    Returns parsed dict.
    """
    base = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current_weather": "true",
        "hourly": "temperature_2m,relativehumidity_2m,windspeed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,weathercode",
        "timezone": timezone
    }
    r = requests.get(base, params=params, timeout=10)
    r.raise_for_status()
    return r.json()

# weather code mapping (Open-Meteo / WMO codes)
WEATHER_CODE_MAP = {
    0: ("Clear sky", "☀️"),
    1: ("Mainly clear", "🌤️"),
    2: ("Partly cloudy", "⛅"),
    3: ("Overcast", "☁️"),
    45: ("Fog", "🌫️"),
    48: ("Depositing rime fog", "🌫️"),
    51: ("Drizzle: Light", "🌦️"),
    53: ("Drizzle: Moderate", "🌦️"),
    55: ("Drizzle: Dense", "🌧️"),
    61: ("Rain: Slight", "🌧️"),
    63: ("Rain: Moderate", "🌧️"),
    65: ("Rain: Heavy", "🌧️"),
    71: ("Snow: Slight", "❄️"),
    73: ("Snow: Moderate", "❄️"),
    75: ("Snow: Heavy", "❄️"),
    80: ("Rain showers: Slight", "🌦️"),
    81: ("Rain showers: Moderate", "🌧️"),
    82: ("Rain showers: Violent", "⛈️"),
    95: ("Thunderstorm", "⛈️"),
    96: ("Thunderstorm with hail", "⛈️"),
    99: ("Severe thunderstorm with hail", "⛈️"),
}

def describe_weathercode(code):
    return WEATHER_CODE_MAP.get(code, ("Unknown", "❓"))

# ---------------------------
# Unit conversion utils
# ---------------------------

def c_to_f(c): return c * 9/5 + 32
def f_to_c(f): return (f - 32) * 5/9

# ---------------------------
# GUI
# ---------------------------

class WeatherApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Advanced Weather App (Free APIs)")
        self.geometry("900x650")
        self.resizable(True, True)
        self.unit = tk.StringVar(value="C")  # "C" or "F"

        self._create_widgets()
        self.current_weather = None
        self.hourly = None
        self.daily = None

    def _create_widgets(self):
        top = ttk.Frame(self)
        top.pack(side="top", fill="x", padx=10, pady=8)

        ttk.Label(top, text="Enter city / ZIP:").pack(side="left")
        self.query_entry = ttk.Entry(top, width=40)
        self.query_entry.pack(side="left", padx=6)
        self.query_entry.bind("<Return>", lambda e: self.search())

        search_btn = ttk.Button(top, text="Search", command=self.search)
        search_btn.pack(side="left", padx=4)

        ttk.Label(top, text="Units:").pack(side="left", padx=(12,4))
        ttk.Radiobutton(top, text="Celsius", variable=self.unit, value="C", command=self.update_display).pack(side="left")
        ttk.Radiobutton(top, text="Fahrenheit", variable=self.unit, value="F", command=self.update_display).pack(side="left")

        # Main content: left info panel + right chart
        main = ttk.Frame(self)
        main.pack(side="top", fill="both", expand=True, padx=10, pady=6)

        self.left = ttk.Frame(main, width=360)
        self.left.pack(side="left", fill="y", padx=(0,10))

        # Info labels
        self.place_label = ttk.Label(self.left, text="Place: —", font=("TkDefaultFont", 12, "bold"))
        self.place_label.pack(anchor="w", pady=(0,6))

        self.current_frame = ttk.LabelFrame(self.left, text="Current Conditions", padding=8)
        self.current_frame.pack(fill="x", pady=(0,8))

        self.temp_label = ttk.Label(self.current_frame, text="Temperature: —")
        self.temp_label.pack(anchor="w")
        self.cond_label = ttk.Label(self.current_frame, text="Condition: —")
        self.cond_label.pack(anchor="w")
        self.wind_label = ttk.Label(self.current_frame, text="Wind speed: —")
        self.wind_label.pack(anchor="w")
        self.hum_label = ttk.Label(self.current_frame, text="Humidity: —")
        self.hum_label.pack(anchor="w")
        self.update_time_label = ttk.Label(self.current_frame, text="Updated at: —")
        self.update_time_label.pack(anchor="w")

        self.daily_frame = ttk.LabelFrame(self.left, text="3-Day Summary", padding=8)
        self.daily_frame.pack(fill="x", pady=(0,8))
        self.daily_text = tk.Text(self.daily_frame, height=8, wrap="word")
        self.daily_text.pack(fill="both", expand=True)
        self.daily_text.configure(state="disabled")

        # Right: plot
        self.right = ttk.Frame(main)
        self.right.pack(side="left", fill="both", expand=True)

        self.figure = plt.Figure(figsize=(6,4), dpi=100)
        self.ax = self.figure.add_subplot(111)
        self.ax.set_title("Hourly Temperature (next 24h)")
        self.ax.set_xlabel("Time")
        self.ax.set_ylabel("Temperature")

        self.canvas = FigureCanvasTkAgg(self.figure, master=self.right)
        self.canvas_widget = self.canvas.get_tk_widget()
        self.canvas_widget.pack(fill="both", expand=True)

        # Status bar
        self.status = ttk.Label(self, text="Ready", relief="sunken", anchor="w")
        self.status.pack(side="bottom", fill="x")

    # ----------------
    # Actions
    # ----------------
    def search(self):
        query = self.query_entry.get().strip()
        if not query:
            messagebox.showinfo("Input required", "Please enter a city name or ZIP code.")
            return
        self.status.config(text="Geocoding...")
        self.set_status_busy(True)
        threading.Thread(target=self._do_search, args=(query,), daemon=True).start()

    def _do_search(self, query):
        try:
            lat, lon, display = geocode_place(query)
            self.status.config(text=f"Location found: {display} — fetching weather...")
            data = fetch_weather(lat, lon)
            self.current_weather = data.get("current_weather", {})
            self.hourly = data.get("hourly", {})
            self.daily = data.get("daily", {})
            # attach place metadata
            self.place_display = display
            self.lat = lat
            self.lon = lon
            self.after(0, self.update_display)
            self.status.config(text="Data loaded.")
        except Exception as e:
            self.current_weather = None
            self.hourly = None
            self.daily = None
            self.after(0, lambda: messagebox.showerror("Error", f"Failed to fetch weather: {e}"))
            self.status.config(text="Error fetching data.")
        finally:
            self.set_status_busy(False)

    def set_status_busy(self, busy):
        if busy:
            self.status.config(relief="sunken")
        else:
            self.status.config(relief="raised")

    def update_display(self):
        """Update text fields and redraw the chart according to selected unit."""
        if not self.current_weather:
            self.place_label.config(text="Place: —")
            self.temp_label.config(text="Temperature: —")
            self.cond_label.config(text="Condition: —")
            self.wind_label.config(text="Wind speed: —")
            self.hum_label.config(text="Humidity: —")
            self.update_time_label.config(text="Updated at: —")
            self.daily_text.configure(state="normal")
            self.daily_text.delete("1.0", "end")
            self.daily_text.configure(state="disabled")
            self.ax.clear()
            self.ax.set_title("Hourly Temperature (next 24h)")
            self.canvas.draw()
            return

        unit = self.unit.get()
        place = getattr(self, "place_display", "—")
        self.place_label.config(text=f"Place: {place} (lat {self.lat:.3f}, lon {self.lon:.3f})")

        # Current weather
        cw = self.current_weather
        temp_c = cw.get("temperature")
        if temp_c is None:
            temp_text = "—"
        else:
            if unit == "C":
                temp_text = f"{temp_c:.1f} °C"
            else:
                temp_text = f"{c_to_f(temp_c):.1f} °F"

        code = int(cw.get("weathercode", -1))
        desc, emoji = describe_weathercode(code)
        wind_ms = cw.get("windspeed")
        wind_text = f"{wind_ms} m/s" if wind_ms is not None else "—"
        # Note: Open-Meteo current_weather doesn't include humidity in the 'current_weather' object;
        # so we try to get nearest hourly humidity at the current time from hourly.
        humidity = "—"
        try:
            if self.hourly:
                times = self.hourly.get("time", [])
                hums = self.hourly.get("relativehumidity_2m", [])
                if times and hums:
                    # find nearest index to current time
                    now_str = cw.get("time")
                    if now_str and now_str in times:
                        idx = times.index(now_str)
                        humidity = f"{hums[idx]} %"
                    else:
                        humidity = f"{hums[0]} %"
        except Exception:
            humidity = "—"

        self.temp_label.config(text=f"Temperature: {temp_text}")
        self.cond_label.config(text=f"Condition: {emoji} {desc} (code {code})")
        self.wind_label.config(text=f"Wind speed: {wind_text}")
        self.hum_label.config(text=f"Humidity: {humidity}")
        self.update_time_label.config(text=f"Updated at: {cw.get('time', '—')}")

        # Daily summary (3 days)
        self.daily_text.configure(state="normal")
        self.daily_text.delete("1.0", "end")
        if self.daily:
            d_dates = self.daily.get("time", [])
            maxs = self.daily.get("temperature_2m_max", [])
            mins = self.daily.get("temperature_2m_min", [])
            codes = self.daily.get("weathercode", [])
            for i in range(min(3, len(d_dates))):
                dt = d_dates[i]
                mx = maxs[i] if i < len(maxs) else None
                mn = mins[i] if i < len(mins) else None
                code = int(codes[i]) if i < len(codes) else -1
                desc, emoji = describe_weathercode(code)
                if mx is None or mn is None:
                    self.daily_text.insert("end", f"{dt}: {emoji} {desc}\n")
                else:
                    if unit == "C":
                        self.daily_text.insert("end", f"{dt}: {emoji} {desc} — {mn:.1f}°C / {mx:.1f}°C\n")
                    else:
                        self.daily_text.insert("end", f"{dt}: {emoji} {desc} — {c_to_f(mn):.1f}°F / {c_to_f(mx):.1f}°F\n")
        else:
            self.daily_text.insert("end", "No daily summary available.\n")
        self.daily_text.configure(state="disabled")

        # Plot hourly temps (next 24 hours)
        self.ax.clear()
        try:
            times = self.hourly.get("time", [])
            temps = self.hourly.get("temperature_2m", [])
            if not times or not temps:
                raise ValueError("Hourly data not available")
            # select next 24 values starting from current hour
            # find current hour index if possible
            now_time = self.current_weather.get("time")
            idx0 = 0
            if now_time in times:
                idx0 = times.index(now_time)
            x_times = []
            y_vals = []
            for i in range(idx0, min(idx0 + 24, len(times))):
                t_iso = times[i]
                # convert to readable hour
                try:
                    t = datetime.fromisoformat(t_iso)
                    label = t.strftime("%H:%M")
                except Exception:
                    label = t_iso
                x_times.append(label)
                val = temps[i]
                if unit == "F":
                    val = c_to_f(val)
                y_vals.append(val)

            self.ax.plot(x_times, y_vals)  # do not set colors/styles per rules
            self.ax.set_title("Hourly Temperature (next 24 hours)")
            self.ax.set_xlabel("Time")
            self.ax.set_ylabel("Temperature (°C)" if unit == "C" else "Temperature (°F)")
            # rotate xticks for readability
            for label in self.ax.get_xticklabels():
                label.set_rotation(45)
            self.figure.tight_layout()
            self.canvas.draw()
        except Exception as e:
            self.ax.text(0.5, 0.5, f"No hourly chart: {e}", ha="center", va="center")
            self.canvas.draw()

# ---------------------------
# Run application
# ---------------------------

if __name__ == "__main__":
    app = WeatherApp()
    app.mainloop()
