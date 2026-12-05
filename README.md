# 🏥 Hospital Service Performance Dashboard
<img width="1598" height="780" alt="image" src="https://github.com/user-attachments/assets/4910fed4-8716-46e7-8403-e4e7d2184064" />

An interactive web dashboard built with **Python, Dash and Plotly** that analyses hospital patient visits: waiting time, consultation time, service cost and patient satisfaction across departments.

🔗 **Live demo:** [hospital-performance-dashboard.onrender.com](https://hospital-performance-dashboard.onrender.com/)

> The demo is hosted on Render's free tier, so the first load may take 30–60 seconds while the app wakes up.

---

## 📌 Overview

This project turns a hospital visit dataset into a clear, accessible dashboard that helps answer questions such as:

- Which departments have the longest waiting times?
- How satisfied are patients, and does waiting longer lower satisfaction?
- How do cost and consultation time differ between departments and visit types?
- How has the number of visits changed over time?

## ✨ Features

- **5 pages** with built-in navigation: Overview, Dashboard, Findings, Dataset, About
- **Interactive filters:** department, visit type, gender and date range, plus a reset button
- **Adjustable waiting-time target** (slider) that updates the KPIs and charts
- **KPI counters:** total visits, average waiting time, visits over the target, average satisfaction, average cost
- **Many chart types:** bubble chart, ranked bar chart, time trend, satisfaction distribution, visit-type comparison, scatter plot, correlation matrix, box plot, histogram, stacked bars and heatmap
- **Uncertainty shown:** 95% confidence-interval error bars when comparing departments
- **Click-to-filter:** click a department in the ranked chart to filter the dashboard
- **Key findings and a recommendation** generated from the currently filtered data
- **Dataset page:** searchable and filterable table, CSV download, variable dictionary, descriptive statistics and frequency tables
- **Automatic data-cleaning log** that explains every change made to the raw data
- **Accessible colours:** colour-blind-safe palettes (Okabe-Ito, Viridis), with labels and symbols so colour is never the only cue

## 📊 Dataset

`hospital_data_clean.csv` contains 100 patient visits from **January to July 2025** across 5 departments (Pediatrics, Maternity, Surgery, Emergency, Outpatient).

| Column | Description | Type |
|---|---|---|
| `Visit_ID` | Unique visit identifier | Categorical (nominal) |
| `Visit_Date` | Date of visit | Date |
| `Department` | Hospital department | Categorical (nominal) |
| `Patient_Gender` | Male / Female | Categorical (nominal) |
| `Visit_Type` | New / Follow-up | Categorical (nominal) |
| `Age` | Patient age in years | Numerical (discrete) |
| `Wait_Time_Min` | Waiting time in minutes | Numerical (discrete) |
| `Consultation_Time_Min` | Consultation time in minutes | Numerical (discrete) |
| `Service_Cost_ETB` | Service cost in Ethiopian Birr | Numerical (continuous) |
| `Patient_Satisfaction` | Rating from 1 (lowest) to 5 | Categorical (ordinal) |

### Data cleaning

On start-up the app loads the data and applies these steps, then shows the results in the **Dataset** page:

1. Standardises column names
2. Trims spaces and unifies spelling of departments, gender and visit type
3. Converts data types (dates and numbers)
4. Removes rows with missing values
5. Removes duplicate records
6. Removes impossible values (rating outside 1–5, negative age, time or cost)
7. Flags unusual values with the IQR rule but **keeps** them, because plausible observations should not be changed without a reason

If a raw `data_set.xlsx` file is placed in the project folder, the app cleans it and saves `hospital_data_clean.csv`. Otherwise it reads the CSV directly.

## 🛠️ Tech Stack

- [Dash](https://dash.plotly.com/) – web framework
- [Plotly](https://plotly.com/python/) – interactive charts
- [pandas](https://pandas.pydata.org/) and [NumPy](https://numpy.org/) – data handling
- [SciPy](https://scipy.org/) – confidence intervals
- [openpyxl](https://openpyxl.readthedocs.io/) – reading Excel files
- [Gunicorn](https://gunicorn.org/) – production server
- [Render](https://render.com/) – hosting

## 📁 Project Structure

```
.
├── app.py                    # Dash app: data cleaning, layout, callbacks
├── hospital_data_clean.csv   # Cleaned dataset
├── requirements.txt          # Python dependencies
└── README.md
```

## 🚀 Run Locally

**1. Clone the repository**

```bash
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>
```

**2. (Optional) Create a virtual environment**

```bash
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

**4. Start the app**

```bash
python app.py
```

**5. Open your browser** at <http://localhost:8060>

## ☁️ Deploy on Render

1. Push the project to GitHub.
2. On Render, create a new **Web Service** and connect the repository.
3. Set the following:
   - **Build command:** `pip install -r requirements.txt`
   - **Start command:** `gunicorn app:server`
4. Deploy. The app exposes `server = app.server` for Gunicorn.

## ⚠️ Limitations

- The dataset has a limited number of records (100 visits), so results should be read as indicative, not conclusive.
- Satisfaction is an ordinal rating, not a continuous measure.
- A relationship between two variables does not prove that one causes the other.

## 👤 Author

**Your Name**
[GitHub](https://github.com/<your-username>)

## 📄 License

This project is released under the [MIT License](LICENSE).
