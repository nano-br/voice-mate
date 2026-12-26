"""Draws the fox into files: `python draw_fox.py FOLDER`. The tests run it in a process of its own, because the platform
without screens that they use has no graphics device. Nothing appears on the screen, and it is the processor that draws.
QSG_RHI_BACKEND says how: d3d11 as in Windows, opengl as in Linux.
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

os.environ.update(QT_QPA_PLATFORM="windows", QSG_RHI_PREFER_SOFTWARE_RENDERER="1", OPENBLAS_NUM_THREADS="1")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QGuiApplication,
    QImage,
    QRhiColorAttachment,
    QRhiReadbackDescription,
    QRhiReadbackResult,
    QRhiTexture,
    QRhiTextureRenderTargetDescription,
)
from PySide6.QtQuick import QQuickRenderControl, QQuickWindow  # noqa: E402

from app.companion.ui.live.fox.acting import Face  # noqa: E402
from app.companion.ui.live.fox.brush import Brush  # noqa: E402
from app.companion.ui.live.fox.fur import Coat, Light, framed, load_fur  # noqa: E402
from app.companion.ui.live.fox.skeleton import Pose  # noqa: E402

NO_DEVICE = 77  # what it ends with where there is none of that kind
SIDE = 160
SHUT = Face(upper_l=-0.4, upper_r=-0.4, lower_l=-0.4, lower_r=-0.4)
SCENES = {
    "front": (Pose(), Face()),
    "back": (Pose(yaw=math.pi), Face()),
    "asleep": (Pose(), SHUT),
}


def draw(control: QQuickRenderControl, folder: Path) -> None:
    device, fur = control.rhi(), load_fur()
    flags = QRhiTexture.Flag.RenderTarget | QRhiTexture.Flag.UsedAsTransferSource
    texture = device.newTexture(QRhiTexture.Format.RGBA8, QSize(SIDE, SIDE), 1, flags)
    assert texture.create()
    target = device.newTextureRenderTarget(QRhiTextureRenderTargetDescription(QRhiColorAttachment(texture)))
    passes = target.newCompatibleRenderPassDescriptor()
    target.setRenderPassDescriptor(passes)
    assert target.create()
    coat = Coat(fur)
    brush = Brush(device, coat)
    view = framed(fur.camera, fur.photo, SIDE, SIDE)
    for name, (pose, face) in SCENES.items():
        for _again in range(2):  # the second time nothing is new to the card
            control.beginFrame()
            cb = control.commandBuffer()
            brush.paint(cb, target, coat.take(pose, face, view, Light((0.2, 0.2, 0.2), 1.0)))
            result, batch = QRhiReadbackResult(), device.nextResourceUpdateBatch()
            batch.readBackTexture(QRhiReadbackDescription(texture), result)
            cb.resourceUpdate(batch)
            control.endFrame()
        shown = bytes(result.data.data())
        image = QImage(shown, SIDE, SIDE, 4 * SIDE, QImage.Format.Format_RGBA8888_Premultiplied)
        if device.isYUpInFramebuffer():
            image = image.flipped(Qt.Orientation.Vertical)
        assert image.save(str(folder / f"{name}.png"))
    brush.release()
    for resource in (target, passes, texture):
        resource.destroy()


def main() -> int:
    app = QGuiApplication(sys.argv[:1])
    control = QQuickRenderControl()
    window = QQuickWindow(control)  # never shown
    if not control.initialize():
        return NO_DEVICE
    draw(control, Path(sys.argv[1]))
    control.invalidate()
    del window, app
    return 0


if __name__ == "__main__":
    os._exit(main())  # with what is on the device gone, there is nothing left to tidy up
