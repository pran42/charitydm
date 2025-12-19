#!/usr/bin/env python3
"""
Simple test runner for CharityHub
"""
import subprocess
import sys
import os
import importlib

def check_requirements_installed():
    """Check if main requirements are already installed"""
    required_packages = [
        'flask', 'flask_mail', 'sklearn', 'numpy', 'pandas',
        'stripe', 'reportlab', 'joblib'
    ]
    
    missing_packages = []
    for package in required_packages:
        try:
            # Try different import names for some packages
            if package == 'sklearn':
                importlib.import_module('sklearn.ensemble')
            else:
                importlib.import_module(package)
        except ImportError:
            missing_packages.append(package)
    
    return len(missing_packages) == 0, missing_packages

def install_requirements():
    """Install required packages"""
    print("Installing requirements...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        print("Requirements installed successfully!")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Failed to install requirements: {e}")
        return False

def run_tests():
    """Run the test suite"""
    print("Running tests...")
    try:
        # Run pytest directly
        result = subprocess.call([sys.executable, "-m", "pytest", "tests/", "-v"])
        return result == 0
    except Exception as e:
        print(f"Error running tests: {e}")
        return False

def main():
    """Main function"""
    print("CharityHub Test Runner")
    print("=" * 50)
    
    # Check if we're in the right directory
    if not os.path.exists("app.py"):
        print("Error: app.py not found. Please run this from the project root.")
        sys.exit(1)
    
    # Check if requirements are already installed
    requirements_installed, missing = check_requirements_installed()
    
    if requirements_installed:
        print("✅ All requirements are already installed.")
    else:
        print(f"📦 Missing packages: {missing}")
        print("Installing requirements...")
        if not install_requirements():
            print("Failed to install requirements. Exiting.")
            sys.exit(1)
    
    # Run tests
    success = run_tests()
    
    if success:
        print("\n✅ All tests passed!")
    else:
        print("\n❌ Some tests failed!")
        sys.exit(1)

if __name__ == '__main__':
    main()