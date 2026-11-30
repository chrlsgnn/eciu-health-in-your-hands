# Quickstart

Commands for Debian/Ubuntu Linux. Run them from the project folder.

## First time only

```bash
# Install Python and Tk (the GUI library)
sudo apt update
sudo apt install -y python3 python3-venv python3-pip python3-tk

# Create the virtual environment and install the dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

## Every time

```bash
# Update Python (system packages)
sudo apt update && sudo apt install --only-upgrade -y python3 python3-venv python3-tk

# Go to the project and activate the environment
source .venv/bin/activate

# Update the dependencies
pip install --upgrade -r requirements.txt

# Run the app
python app.py                  # or: python app.py photo.jpg [reference.jpg]

# When finished
deactivate
```

> If a Python update changes its minor version (e.g. 3.12 → 3.13), recreate the environment:
> `rm -rf .venv && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
