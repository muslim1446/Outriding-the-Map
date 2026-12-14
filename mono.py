import os
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import filedialog, messagebox


def find_ghostscript():
    """Finds the Ghostscript executable across Windows, Mac, and Linux."""
    candidates = ["gswin64c", "gswin32c", "gs"]
    for cmd in candidates:
        if shutil.which(cmd):
            return cmd

    # Fallback check for standard Windows installation paths
    if sys.platform == "win32":
        program_files = [
            os.environ.get("ProgramFiles", r"C:\Program Files"),
            os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        ]
        for base in program_files:
            gs_dir = os.path.join(base, "gs")
            if os.path.exists(gs_dir):
                for folder in sorted(os.listdir(gs_dir), reverse=True):
                    exe_path = os.path.join(gs_dir, folder, "bin", "gswin64c.exe")
                    if os.path.exists(exe_path):
                        return exe_path
    return None


def convert_pdf_to_safe_grayscale():
    # Initialize hidden Tkinter root window for native File Explorer dialog
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    # 1. Open File Explorer to pick input PDF
    input_pdf = filedialog.askopenfilename(
        title="Select Interior PDF to Convert to Black & White",
        filetypes=[("PDF Files", "*.pdf"), ("All Files", "*.*")],
    )

    if not input_pdf:
        print("Operation cancelled by user.")
        return

    # 2. Check for Ghostscript engine
    gs_cmd = find_ghostscript()
    if not gs_cmd:
        messagebox.showerror(
            "Ghostscript Missing",
            "Ghostscript is required to safely convert all PDF types.\n\n"
            "Please install Ghostscript (gswin64c / gs) and try again.",
        )
        return

    # 3. Auto-generate safe output filename in the same folder
    folder, filename = os.path.split(input_pdf)
    name, ext = os.path.splitext(filename)
    output_pdf = os.path.join(folder, f"{name}_PRINT_BW{ext}")

    print(f"Processing: {input_pdf}")
    print("Applying print-safe grayscale & flattening...")

    # 4. Safe-Harbor Ghostscript Command
    # -sColorConversionStrategy=Gray : Converts RGB, CMYK, Spot, Lab to pure DeviceGray
    # -dPDFSETTINGS=/prepress        : 300 DPI images, embeds fonts, preserves page size
    # -dCompatibilityLevel=1.4       : Flattens transparencies (safe for all RIP printers)
    command = [
        gs_cmd,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        "-dPDFSETTINGS=/prepress",
        "-sColorConversionStrategy=Gray",
        "-dProcessColorModel=/DeviceGray",
        "-dColorImageDownsampleType=/Bicubic",
        "-dColorImageResolution=300",
        "-dGrayImageDownsampleType=/Bicubic",
        "-dGrayImageResolution=300",
        "-dMonoImageDownsampleType=/Subsample",
        "-dMonoImageResolution=1200",
        "-dEmbedAllFonts=true",
        "-dSubsetFonts=true",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        f"-sOutputFile={output_pdf}",
        input_pdf,
    ]

    try:
        subprocess.run(command, check=True)
        print(f"Success! Saved to: {output_pdf}")
        messagebox.showinfo(
            "Conversion Complete",
            f"Your print-ready B&W PDF has been saved:\n\n{output_pdf}",
        )
    except subprocess.CalledProcessError as e:
        print(f"Error during conversion: {e}")
        messagebox.showerror(
            "Conversion Failed",
            "An error occurred while processing the PDF.\n"
            "Ensure the file is not password-protected or corrupted.",
        )


if __name__ == "__main__":
    convert_pdf_to_safe_grayscale()
