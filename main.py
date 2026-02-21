from PyQt6 import QtWidgets, QtGui, QtCore
from PIL import Image
from pathlib import Path
import sys
import argparse
from multiprocessing import Pool
from time import perf_counter
from io import BytesIO


class Label(QtWidgets.QLabel):
    def __init__(self, text):
        super().__init__(text=text)
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        font = QtGui.QFont("Arial", 16)
        font.setBold(True)
        self.setFont(font)
        self.setFixedSize(300, 50)


class Button(QtWidgets.QPushButton):
    def __init__(self, text):
        super().__init__(text=text)
        font = QtGui.QFont("Arial", 16)
        font.setBold(True)
        self.setFont(font)
        self.setFixedSize(300, 50)


def process_image(args):
    number, image_path = args
    time_start = perf_counter()

    try:
        image = Image.open(image_path)
        width, height = image.size
        block_size = max(1, min(width, height) // 30)

        new_width = max(1, width // block_size)
        new_height = max(1, height // block_size)

        pixelated = image.resize(
            (new_width, new_height),
            Image.Resampling.NEAREST
        ).resize(
            (width, height),
            Image.Resampling.NEAREST
        )

        gray = pixelated.convert('L')
        green_img = Image.new('RGB', gray.size)
        num_shades = 16

        pixels = gray.load()
        green_pixels = green_img.load()

        for y in range(gray.height):
            for x in range(gray.width):
                gray_value = pixels[x, y]
                shade_level = (gray_value * num_shades) // 256
                green_intensity = int((shade_level / (num_shades - 1)) * 255)
                green_pixels[x, y] = (0, green_intensity, 0)

        buffer = BytesIO()
        green_img.save(buffer, format='PNG')
        image_data = buffer.getvalue()

        time_stop = perf_counter()
        return number, image_data, time_stop - time_start

    except Exception as e:
        return number, None, 0, str(e)


class Window(QtWidgets.QMainWindow):
    def __init__(self, num_of_images):
        super().__init__()
        self.setWindowTitle("MultiImaging")
        self.setFixedSize(1500, 800)
        self.central = QtWidgets.QWidget()
        self.setCentralWidget(self.central)
        self.layout = QtWidgets.QVBoxLayout(self.central)

        self.num_of_images = num_of_images

        self.images = dict()
        self.image_times = dict()
        self.image_paths = dict()

        self.create_image_containers()

        self.start_button_container = QtWidgets.QWidget()
        self.start_button_layout = QtWidgets.QHBoxLayout(self.start_button_container)
        self.start_button = Button("Generate")
        self.start_button.setFixedSize(300, 50)
        self.start_button.clicked.connect(self.generate)
        self.start_button_layout.addWidget(self.start_button)
        self.layout.addWidget(self.start_button_container)

        self.pool = None

    def create_image_containers(self):
        self.images_container = QtWidgets.QWidget()
        self.images_layout = QtWidgets.QHBoxLayout(self.images_container)
        self.images_layout.addStretch(1)

        for i in range(1, self.num_of_images + 1):
            self.create_container(i)

        self.layout.addWidget(self.images_container)

    def create_container(self, number):
        container = QtWidgets.QWidget()
        container_layout = QtWidgets.QVBoxLayout(container)

        image_label = Label(f"Image {number}")
        container_layout.addWidget(image_label)

        image = QtWidgets.QLabel()
        image.setScaledContents(True)
        image.setFixedSize(300, 300)
        container_layout.addWidget(image)
        self.images[number] = image

        image_time = Label("Time:")
        container_layout.addWidget(image_time)
        self.image_times[number] = image_time

        image_button = Button("Open")
        image_button.clicked.connect(lambda checked, n=number: self.open_image(n))
        container_layout.addWidget(image_button)

        self.images_layout.addWidget(container)
        self.images_layout.addStretch(1)

    def open_image(self, number):
        file, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Select Image", str(Path.cwd() / "images"),
                                                        "Image Files (*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp)")
        if file and Path(file).exists():
            self.image_paths[number] = Path(file)
            pixmap = QtGui.QPixmap(file)
            self.images[number].setPixmap(pixmap)
            self.image_times[number].setText("Time:")

    def generate(self):
        if len(self.image_paths) != self.num_of_images:
            return

        self.start_button.setEnabled(False)
        self.start_button.setText("Processing...")

        tasks = [(number, path) for number, path in self.image_paths.items()]

        self.worker_thread = QtCore.QThread()
        self.worker = Worker(tasks)
        self.worker.moveToThread(self.worker_thread)

        self.worker_thread.started.connect(self.worker.process)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker.result_ready.connect(self.update_image)
        self.worker.finished.connect(self.processing_done)

        self.worker_thread.start()

    def update_image(self, number, image_data, processing_time):
        pixmap = QtGui.QPixmap()
        pixmap.loadFromData(image_data)

        scaled_pixmap = pixmap.scaled(
            self.images[number].size(),
            QtCore.Qt.AspectRatioMode.KeepAspectRatio,
            QtCore.Qt.TransformationMode.SmoothTransformation
        )

        self.images[number].setPixmap(scaled_pixmap)
        self.image_times[number].setText(f"Time: {processing_time:.3f}s")

    def processing_done(self):
        self.start_button.setEnabled(True)
        self.start_button.setText("Generate")


class Worker(QtCore.QObject):
    finished = QtCore.pyqtSignal()
    result_ready = QtCore.pyqtSignal(int, bytes, float)

    def __init__(self, tasks):
        super().__init__()
        self.tasks = tasks

    def process(self):
        with Pool() as pool:
            results = pool.map(process_image, self.tasks)

            for result in results:
                if len(result) == 4:
                    number, _, _, error = result
                    print(f"Error processing image {number}: {error}")
                else:
                    number, image_data, proc_time = result
                    self.result_ready.emit(number, image_data, proc_time)

        self.finished.emit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("-n", "--number", dest="number", type=int, default=4)
    args, _ = parser.parse_known_args()
    app = QtWidgets.QApplication(sys.argv)
    window = Window(num_of_images=args.number)
    window.show()
    sys.exit(app.exec())
