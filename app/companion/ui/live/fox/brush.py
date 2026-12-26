"""Draws the tufts of the fox (fur.py) with the graphics interface of Qt, into whatever target it is given.

Three steps for every picture. First each tuft finds out how it is bent, where it is and in which light: one pixel of a
small table for each of them, so that nothing is counted three times. Then those that can be seen are painted one over
the other, from the farthest to the nearest, and the balls of the eyes hide those behind them. Last the picture goes
over its shadow on the floor, and the eyes are painted where the fur leaves them open.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray
from PySide6.QtCore import QByteArray, QFile, QIODevice, QSize
from PySide6.QtGui import (
    QColor,
    QImage,
    QRhi,
    QRhiBuffer,
    QRhiColorAttachment,
    QRhiCommandBuffer,
    QRhiDepthStencilClearValue,
    QRhiGraphicsPipeline,
    QRhiRenderBuffer,
    QRhiRenderPassDescriptor,
    QRhiRenderTarget,
    QRhiResource,
    QRhiResourceUpdateBatch,
    QRhiSampler,
    QRhiShaderResourceBinding,
    QRhiShaderResourceBindings,
    QRhiShaderStage,
    QRhiTexture,
    QRhiTextureRenderTarget,
    QRhiTextureRenderTargetDescription,
    QRhiTextureSubresourceUploadDescription,
    QRhiTextureUploadDescription,
    QRhiTextureUploadEntry,
    QRhiVertexInputAttribute,
    QRhiVertexInputBinding,
    QRhiVertexInputLayout,
    QRhiViewport,
    QShader,
)

from app.companion.ui.live.fox.fur import FILE, MUCH, PARTS, ROWS, WIDTH, Coat, Moment
from app.companion.ui.live.fox.lids import LID_ROWS, LIDS

SHADERS: Final = Path(__file__).resolve().parents[1] / "shaders"
_Format = QRhiTexture.Format
_Stage = QRhiShaderResourceBinding.StageFlag
_Topology = QRhiGraphicsPipeline.Topology
_FRAME_BYTES: Final = ROWS * 16
_EYES_BYTES: Final = 58 * 16
_BENDS_BYTES: Final = (PARTS + MUCH + len(LIDS) * LID_ROWS) * 16
_NOTHING: Final = QColor(0, 0, 0, 0)
_CORNERS: Final = 3  # of a tuft


class Brush:
    """One for every coat and every graphics device. All of it happens on the thread that draws."""

    def __init__(self, rhi: QRhi, coat: Coat) -> None:
        self._rhi = rhi
        self._coat = coat
        self._resources: list[QRhiResource] = []
        self._sized: list[QRhiResource] = []  # what goes with the size of the picture
        self._size = (0, 0)
        self._first: QRhiResourceUpdateBatch | None = None
        self._many = 0  # tufts that show from here
        try:
            self._build()
        except RuntimeError:
            self.release()
            raise

    # --- what never changes ---------------------------------------------------------------------

    def _build(self) -> None:
        rhi, fur = self._rhi, self._coat.fur
        for kind in (_Format.RGBA32F, _Format.RGBA16F):
            if not rhi.isTextureFormatSupported(kind, QRhiTexture.Flag.RenderTarget):
                raise RuntimeError("the graphics device cannot paint exact numbers")
        self._first = batch = rhi.nextResourceUpdateBatch()
        near, no_mips, edge = QRhiSampler.Filter.Nearest, QRhiSampler.Filter.None_, QRhiSampler.AddressMode.ClampToEdge
        linear = QRhiSampler.Filter.Linear
        self._exact = self._keep(rhi.newSampler(near, near, no_mips, edge, edge))
        self._soft = self._keep(rhi.newSampler(linear, linear, linear, edge, edge))
        # The shadow has no smaller copies of itself. OpenGL gives nothing at all when it is asked to mix them.
        self._plain = self._keep(rhi.newSampler(linear, linear, no_mips, edge, edge))
        uniform, dynamic = QRhiBuffer.UsageFlag.UniformBuffer, QRhiBuffer.Type.Dynamic
        self._frame = self._keep(rhi.newBuffer(dynamic, uniform, _FRAME_BYTES))
        self._eyes = self._keep(rhi.newBuffer(dynamic, uniform, _EYES_BYTES))
        self._bends = self._keep(rhi.newBuffer(dynamic, uniform, _BENDS_BYTES))
        self._order = self._keep(rhi.newBuffer(dynamic, QRhiBuffer.UsageFlag.VertexBuffer, _CORNERS * 4 * fur.count))
        tables = [
            self._table(_Format.RGBA32F, fur.places.reshape(fur.rows, WIDTH, 4), batch),
            self._table(_Format.RGBA16F, fur.shapes, batch),
            self._table(_Format.RGBA8, fur.tones, batch),
            self._table(_Format.RGBA16F, fur.forms, batch),
        ]
        self._strands, self._room = (self._picture(FILE.with_name(name), batch) for name in ("iris.webp", "room.webp"))
        self._shadow = self._table(_Format.R8, fur.shadow, batch)

        flag = QRhiTexture.Flag.RenderTarget
        size = QSize(WIDTH, fur.rows)
        self._settled = [
            self._keep(rhi.newTexture(kind, size, 1, flag))
            for kind in (_Format.RGBA32F, _Format.RGBA16F, _Format.RGBA8)
        ]
        self._table_target, table_pass = self._target(self._settled, self._resources)
        self._settles = self._bindings(tables, second=self._bends)
        self._settle = self._pipeline("screen.vert", "settle.frag", self._settles, table_pass, targets=3)

    def _table(self, kind: QRhiTexture.Format, numbers: NDArray[Any], batch: QRhiResourceUpdateBatch) -> QRhiTexture:
        high, wide = numbers.shape[:2]
        texture = self._keep(self._rhi.newTexture(kind, QSize(wide, high)))
        what = QRhiTextureSubresourceUploadDescription()
        what.setData(QByteArray(np.ascontiguousarray(numbers).tobytes()))
        what.setSourceSize(QSize(wide, high))
        batch.uploadTexture(texture, QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, what)))
        return texture

    def _picture(self, file: Path, batch: QRhiResourceUpdateBatch) -> QRhiTexture:
        image = QImage(str(file)).convertToFormat(QImage.Format.Format_RGBA8888)
        if image.isNull():
            raise RuntimeError(f"cannot read {file.name}")
        flags = QRhiTexture.Flag.MipMapped | QRhiTexture.Flag.UsedWithGenerateMips
        texture = self._keep(self._rhi.newTexture(_Format.RGBA8, image.size(), 1, flags))
        whole = QRhiTextureUploadEntry(0, 0, QRhiTextureSubresourceUploadDescription(image))
        batch.uploadTexture(texture, QRhiTextureUploadDescription(whole))
        batch.generateMips(texture)
        return texture

    # --- what goes with the size of the picture ---------------------------------------------------

    def _resize(self, target: QRhiRenderTarget) -> None:
        size = target.pixelSize()
        if (size.width(), size.height()) == self._size:
            return
        self._forget(self._sized)
        self._size = (size.width(), size.height())
        rhi, sized = self._rhi, self._sized
        self._painted = self._keep(rhi.newTexture(_Format.RGBA8, size, 1, QRhiTexture.Flag.RenderTarget), sized)
        depth = self._keep(rhi.newRenderBuffer(QRhiRenderBuffer.Type.DepthStencil, size), sized)
        self._paper, paper_pass = self._target([self._painted], sized, depth)
        self._balls = self._bindings([], sized, self._eyes)
        self._tufts = self._bindings(self._settled, sized, self._eyes)
        self._casts = self._bindings([self._shadow], sized)
        self._overs = self._bindings([self._painted], sized, self._eyes)
        self._lives = self._bindings([self._painted, self._strands, self._room], sized, self._eyes)
        strip = _Topology.TriangleStrip
        self._ball = self._pipeline(
            "ball.vert", "ball.frag", self._balls, paper_pass, sized, topology=strip, tests=True, hides=True
        )
        self._tuft = self._pipeline(
            "tuft.vert", "tuft.frag", self._tufts, paper_pass, sized, tests=True, over=True, numbered=True
        )
        last = target.renderPassDescriptor()
        self._cast = self._pipeline("shadow.vert", "shadow.frag", self._casts, last, sized, topology=strip, over=True)
        self._over = self._pipeline("screen.vert", "over.frag", self._overs, last, sized, over=True)
        self._eye = self._pipeline("ball.vert", "eye.frag", self._lives, last, sized, topology=strip)

    # --- every picture ----------------------------------------------------------------------------

    def paint(self, cb: QRhiCommandBuffer, target: QRhiRenderTarget, moment: Moment) -> None:
        self._resize(target)
        rhi, fur = self._rhi, self._coat.fur
        batch, self._first = self._first or rhi.nextResourceUpdateBatch(), None
        clip = rhi.clipSpaceCorrMatrix()
        downwards = -1.0 if rhi.isYUpInFramebuffer() else 1.0
        moment.numbers[7] = (clip.row(1).y(), clip.row(2).z(), clip.row(2).w(), downwards)
        batch.updateDynamicBuffer(self._frame, 0, moment.numbers.tobytes())
        batch.updateDynamicBuffer(self._eyes, 0, moment.eyes.tobytes())
        batch.updateDynamicBuffer(self._bends, 0, moment.bends.tobytes())
        if moment.order is not None:
            batch.updateDynamicBuffer(self._order, 0, np.repeat(moment.order, _CORNERS).tobytes())
            self._many = len(moment.order)

        clear = QRhiDepthStencilClearValue(1.0, 0)
        cb.beginPass(self._table_target, _NOTHING, clear, batch)
        self._use(cb, self._settle, self._settles, (WIDTH, fur.rows))
        cb.draw(3)
        cb.endPass()

        cb.beginPass(self._paper, _NOTHING, clear)
        self._use(cb, self._ball, self._balls, self._size)
        cb.draw(4, 2)
        self._use(cb, self._tuft, self._tufts, self._size)
        cb.setVertexInput(0, [(self._order, 0)])
        cb.draw(_CORNERS * self._many)
        cb.endPass()

        cb.beginPass(target, _NOTHING, clear)
        self._use(cb, self._cast, self._casts, self._size)
        cb.draw(4)
        self._use(cb, self._over, self._overs, self._size)
        cb.draw(3)
        self._use(cb, self._eye, self._lives, self._size)
        cb.draw(4, 2)
        cb.endPass()

    def _use(
        self,
        cb: QRhiCommandBuffer,
        pipeline: QRhiGraphicsPipeline,
        bindings: QRhiShaderResourceBindings,
        size: tuple[int, int],
    ) -> None:
        cb.setGraphicsPipeline(pipeline)
        cb.setViewport(QRhiViewport(0, 0, *size))
        cb.setShaderResources(bindings)

    def release(self) -> None:
        """Before the graphics device goes away: Python would destroy them whenever it likes, perhaps after it."""
        if self._first is not None:
            self._first.release()  # it was never used, and the device has only a few of them
            self._first = None
        self._forget(self._sized)
        self._forget(self._resources)
        self._size = (0, 0)

    # --- how things are made ----------------------------------------------------------------------

    def _keep[T: QRhiResource](self, resource: T, among: list[QRhiResource] | None = None) -> T:
        if not resource.create():  # type: ignore[attr-defined]  # every kind has it, the base does not
            raise RuntimeError(f"the graphics device refuses a {type(resource).__name__}")
        (self._resources if among is None else among).append(resource)
        return resource

    def _forget(self, resources: list[QRhiResource]) -> None:
        for resource in reversed(resources):
            resource.destroy()
        resources.clear()

    def _target(
        self, textures: list[QRhiTexture], among: list[QRhiResource], depth: QRhiRenderBuffer | None = None
    ) -> tuple[QRhiTextureRenderTarget, QRhiRenderPassDescriptor]:
        what = QRhiTextureRenderTargetDescription()
        what.setColorAttachments([QRhiColorAttachment(texture) for texture in textures])
        if depth is not None:
            what.setDepthStencilBuffer(depth)
        target = self._rhi.newTextureRenderTarget(what)
        passes = target.newCompatibleRenderPassDescriptor()
        among.append(passes)
        target.setRenderPassDescriptor(passes)
        return self._keep(target, among), passes

    def _bindings(
        self,
        textures: list[QRhiTexture],
        among: list[QRhiResource] | None = None,
        second: QRhiBuffer | None = None,
    ) -> QRhiShaderResourceBindings:
        """The numbers of the moment, those of the eyes or of what bends for the shaders that ask for them, and some
        textures."""
        both = _Stage.VertexStage | _Stage.FragmentStage
        each = [QRhiShaderResourceBinding.uniformBuffer(0, both, self._frame)]
        if second is not None:
            each.append(QRhiShaderResourceBinding.uniformBuffer(1, both, second))
        samplers = {self._strands: self._soft, self._room: self._soft, self._shadow: self._plain}
        for number, texture in enumerate(textures, 2):
            sampler = samplers.get(texture, self._exact)
            each.append(QRhiShaderResourceBinding.sampledTexture(number, both, texture, sampler))
        bindings = self._rhi.newShaderResourceBindings()
        bindings.setBindings(each)
        return self._keep(bindings, among)

    def _pipeline(
        self,
        vertex: str,
        fragment: str,
        bindings: QRhiShaderResourceBindings,
        passes: QRhiRenderPassDescriptor,
        among: list[QRhiResource] | None = None,
        *,
        topology: QRhiGraphicsPipeline.Topology = _Topology.Triangles,
        targets: int = 1,
        tests: bool = False,  # nothing shows behind the balls of the eyes
        hides: bool = False,  # and they are what hides it
        over: bool = False,  # what is there already shows through; or else it is gone
        numbered: bool = False,  # every corner says of which tuft it is
    ) -> QRhiGraphicsPipeline:
        pipeline = self._rhi.newGraphicsPipeline()
        blend, factor = QRhiGraphicsPipeline.TargetBlend(), QRhiGraphicsPipeline.BlendFactor
        if over:
            blend.enable = True  # type: ignore[assignment]  # wrong in the stubs, as the next two
            blend.srcColor = blend.srcAlpha = factor.One  # type: ignore[assignment]
            blend.dstColor = blend.dstAlpha = factor.OneMinusSrcAlpha  # type: ignore[assignment]
        pipeline.setTargetBlends([blend] * targets)
        pipeline.setTopology(topology)
        pipeline.setCullMode(QRhiGraphicsPipeline.CullMode(0))
        pipeline.setDepthTest(tests)
        pipeline.setDepthWrite(hides)
        pipeline.setDepthOp(QRhiGraphicsPipeline.CompareOp.LessOrEqual)
        pipeline.setShaderStages(
            [
                QRhiShaderStage(QRhiShaderStage.Type.Vertex, _shader(vertex)),
                QRhiShaderStage(QRhiShaderStage.Type.Fragment, _shader(fragment)),
            ]
        )
        layout = QRhiVertexInputLayout()
        if numbered:
            layout.setBindings([QRhiVertexInputBinding(4)])
            layout.setAttributes([QRhiVertexInputAttribute(0, 0, QRhiVertexInputAttribute.Format.UInt, 0)])
        pipeline.setVertexInputLayout(layout)
        pipeline.setShaderResourceBindings(bindings)
        pipeline.setRenderPassDescriptor(passes)
        return self._keep(pipeline, among)


def _shader(name: str) -> QShader:
    file = QFile(str(SHADERS / f"{name}.qsb"))
    if not file.open(QIODevice.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"cannot read {name}")
    shader = QShader.fromSerialized(file.readAll())
    if not shader.isValid():
        raise RuntimeError(f"{name} is not a shader")
    return shader
