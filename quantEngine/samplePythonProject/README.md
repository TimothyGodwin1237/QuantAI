# Python Project Setup

## 1. Clone the repository

git clone <your-repository>

## 2. Enter the project directory

cd samplePythonProject

## 3. Create the Python 3.13 virtual environment

py -3.13 -m venv .venv

## 4. Activate the virtual environment

.\.venv\Scripts\Activate.ps1

## 5. Verify Python version

python --version

## 6. Install all project dependencies

pip install -r requirements.txt

## 7. Run the application

python main.py


## Complete Setup

git clone <your-repository>
cd samplePythonProject
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py


## Project Structure

samplePythonProject/
│
├── .venv/
├── main.py
├── requirements.txt
├── .gitignore
└── README.md


## Notes

- `.venv/` is not committed to Git.
- `requirements.txt` contains the project's Python dependencies.
- Python 3.13 is required for this project.
- After cloning the project on a new laptop, recreate `.venv` and install dependencies using `requirements.txt`.