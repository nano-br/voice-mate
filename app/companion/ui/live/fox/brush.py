"""Draws the tufts of the fox (fur.py) with the graphics interface of Qt, into whatever target it is given.

Some steps for every picture. First each tuft finds out how it is bent, where it is and in which light: one pixel of a
small table for each of them, so that nothing is counted three times. Then those that can be seen are painted one over
the other, from the farthest to the nearest, and the balls of the eyes hide those behind them. So does what is inside an
open mouth (jaws.py), which gets a small picture of its own, with smooth edges, only as far as the window between the
lips. A light behind the fox comes through its fur where the outline is near, and two small copies of the picture tell
where that is. Last all of it goes over its shadow on the floor: the mouth, the fur around it, and the eyes where the fur
leaves them open.
"""

from __future__ import annotations

import math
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
from app.companion.ui.live.fox.jaws import CORNER, MOUTH_ROWS
from app.companion.ui.live.fox.lids import EYE_ROWS, LID_ROWS, LIDS

SHADERS: Final = Path(__file__).resolve().parents[1] / "shaders"
_Format = QRhiTexture.Format
_Stage = QRhiShaderResourceBinding.StageFlag
_Topology = QRhiGraphicsPipeline.Topology
_FRAME_BYTES: Final = ROWS * 16
_EYES_BYTES: Final = len(LIDS) * EYE_ROWS * 16
_BENDS_BYTES: Final = (PARTS + MUCH + len(LIDS) * LID_ROWS) * 16
_MOUTH_BYTES: Final = MOUTH_ROWS * 16
_BEHIND: Final = (
    0.012  # so much farther away than it is the fur sees what is inside the mouth: lips are made of tufts too
)
_SMOOTH: Final = 4  # points for each one of the picture of the mouth
_ROUGH: Final = 3.5  # points of the small copies of the picture, as far as a light behind the fox comes into its fur
_NOTHING: Final = QColor(0, 0, 0, 0)
_RIM: Final = 92  # the row of the light behind it in the block of the shaders (fur.glsl)
_GRAIN: Final = (17, 3)  # and where that has how small the small copies are
_CORNERS: Final = 3  # of a tuft


class Brush:
    """One for every coat and every graphics device. All of it happens on the thread that draws."""

    def __init__(self, rhi: QRhi, coat: Coat, *, outlined: bool = True) -> None:
        self._rhi = rhi
        self._outlined = outlined  # the light behind it shines through the fur at its edge
        self._coat = coat
        self._resources: list[QRhiResource] = []
        self._sized: list[QRhiResource] = []  # what goes with the size of the picture
        self._size = (0, 0)
        self._side = 0  # of the square for the mouth
        self._grain = 1.0  # so many points of the picture lie side by side in one of its small copies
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
        self._strands = self._picture(FILE.with_name("iris.webp"), batch)
        jaws, still = fur.jaws, QRhiBuffer.Type.Immutable
        solid, corners = jaws.solid.tobytes(), QRhiBuffer.UsageFlag.VertexBuffer
        self._solid = self._keep(rhi.newBuffer(still, corners, len(solid)))
        self._soft_parts = self._keep(rhi.newBuffer(dynamic, corners, jaws.soft * CORNER * 4))
        self._fields = self._keep(rhi.newBuffer(still, QRhiBuffer.UsageFlag.IndexBuffer, jaws.index.nbytes))
        batch.uploadStaticBuffer(self._solid, solid)
        batch.uploadStaticBuffer(self._fields, jaws.index.tobytes())
        # The same numbers twice: for the whole picture, and for the square of the mouth.
        self._mouths = [self._keep(rhi.newBuffer(dynamic, uniform, _MOUTH_BYTES)) for _ in range(2)]
        self._shadow = self._table(_Format.R8, fur.shadow, batch)

        flag = QRhiTexture.Flag.RenderTarget
        size = QSize(WIDTH, fur.rows)
        self._settled = [
            self._keep(rhi.newTexture(kind, size, 1, flag))
            for kind in (_Format.RGBA32F, _Format.RGBA16F, _Format.RGBA8)
        ]
        self._table_target, table_pass = self._target([QRhiColorAttachment(t) for t in self._settled], self._resources)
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

    def _resize(self, target: QRhiRenderTarget, side: int, reach: float) -> None:
        size, grain = target.pixelSize(), _grain(reach)
        if (size.width(), size.height(), side, grain) == (*self._size, self._side, self._grain):
            return
        self._forget(self._sized)
        self._size, self._side, self._grain = (size.width(), size.height()), side, grain
        rhi, sized = self._rhi, self._sized
        self._painted = self._keep(rhi.newTexture(_Format.RGBA8, size, 1, QRhiTexture.Flag.RenderTarget), sized)
        depth = self._keep(rhi.newRenderBuffer(QRhiRenderBuffer.Type.DepthStencil, size), sized)
        self._paper, paper_pass = self._target([QRhiColorAttachment(self._painted)], sized, depth)
        square, inner_pass, smooth = self._framed(side)
        few = QSize(math.ceil(size.width() / grain), math.ceil(size.height() / grain))
        copies = [self._keep(rhi.newTexture(_Format.RGBA8, few, 1, QRhiTexture.Flag.RenderTarget), sized) for _ in "ab"]
        (self._small, small_pass), (self._shine, _) = [self._target([QRhiColorAttachment(c)], sized) for c in copies]
        self._few = (few.width(), few.height())
        self._balls = self._bindings([], sized, self._eyes)
        self._tufts = self._bindings(self._settled, sized, self._eyes)
        self._casts = self._bindings([self._shadow], sized)
        self._finds = self._bindings([self._painted, square], sized, self._eyes, mixes=True)
        self._gleams = self._bindings([copies[0]], sized, mixes=True)
        self._overs = self._bindings([self._painted, copies[1]], sized, mixes=True)
        self._lives = self._bindings([self._painted, copies[1], self._strands], sized, self._eyes, mixes=True)
        strip = _Topology.TriangleStrip
        self._ball = self._pipeline(
            "ball.vert", "ball.frag", self._balls, paper_pass, sized, topology=strip, tests=True, hides=True
        )
        self._tuft = self._pipeline(
            "tuft.vert", "tuft.frag", self._tufts, paper_pass, sized, tests=True, over=True, numbered=True
        )
        # What is inside the mouth: first the window between the lips, and then what shows through it. For the fur only
        # how far away that is.
        whole, near = self._mouths
        self._opens = [
            self._hollow("window.frag", whole, paper_pass),
            self._hollow("window.frag", near, inner_pass, smooth),
        ]
        self._fills = [
            self._hollow("window.frag", whole, paper_pass, through=True),
            self._hollow("jaws.frag", near, inner_pass, smooth, through=True, shows=True),
        ]
        self._dims = self._hollow("jaws.frag", whole, paper_pass, through=True, dims=True)
        self._cover = self._pipeline("screen.vert", "cover.frag", self._finds, small_pass, sized)
        self._glow = self._pipeline("screen.vert", "glow.frag", self._gleams, small_pass, sized)
        last = target.renderPassDescriptor()
        self._cast = self._pipeline("shadow.vert", "shadow.frag", self._casts, last, sized, topology=strip, over=True)
        self._between = self._pipeline("mouth.vert", "mouth.frag", self._finds, last, sized, topology=strip, over=True)
        self._over = self._pipeline("screen.vert", "over.frag", self._overs, last, sized, over=True)
        self._eye = self._pipeline("ball.vert", "eye.frag", self._lives, last, sized, topology=strip)

    def _framed(self, side: int) -> tuple[QRhiTexture, QRhiRenderPassDescriptor, int]:
        """The square an open mouth is painted in, with smooth edges where the graphics device can make them: teeth are
        small, and a saw would run along them whenever it speaks."""
        rhi, sized, size = self._rhi, self._sized, QSize(side, side)
        smooth = _SMOOTH if _SMOOTH in rhi.supportedSampleCounts() else 1
        square = self._keep(rhi.newTexture(_Format.RGBA8, size, 1, QRhiTexture.Flag.RenderTarget), sized)
        depth = self._keep(rhi.newRenderBuffer(QRhiRenderBuffer.Type.DepthStencil, size, smooth), sized)
        if smooth > 1:
            many = self._keep(rhi.newRenderBuffer(QRhiRenderBuffer.Type.Color, size, smooth), sized)
            colours = QRhiColorAttachment(many)
            colours.setResolveTexture(square)
        else:
            colours = QRhiColorAttachment(square)
        self._inner, passes = self._target([colours], sized, depth)
        return square, passes, smooth

    # --- every picture ----------------------------------------------------------------------------

    def paint(self, cb: QRhiCommandBuffer, target: QRhiRenderTarget, moment: Moment) -> None:
        lit, reach = bool(moment.numbers[_RIM, :3].any()), float(moment.numbers[_RIM, 3])
        self._resize(target, moment.side, reach)
        moment.numbers[_GRAIN] = self._grain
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

        mouth = moment.mouth
        if mouth is not None:
            whole = mouth.numbers.copy()
            whole[0] = 0.0, 0.0, 0.0, _BEHIND
            batch.updateDynamicBuffer(self._mouths[0], 0, whole.tobytes())
            batch.updateDynamicBuffer(self._mouths[1], 0, mouth.numbers.tobytes())
            batch.updateDynamicBuffer(self._soft_parts, 0, mouth.corners.tobytes())

        clear = QRhiDepthStencilClearValue(1.0, 0)
        cb.beginPass(self._table_target, _NOTHING, clear, batch)
        self._use(cb, self._settle, self._settles, (WIDTH, fur.rows))
        cb.draw(3)
        cb.endPass()

        if mouth is not None:
            cb.beginPass(self._inner, _NOTHING, clear)
            self._look_into(cb, 1, (self._side, self._side))
            cb.endPass()

        cb.beginPass(self._paper, _NOTHING, clear)
        beyond = min(moment.beyond, self._many)
        if mouth is not None:
            self._look_into(cb, 0, self._size, veiled=beyond == 0)
        self._use(cb, self._ball, self._balls, self._size)
        cb.draw(4, 2)
        if beyond > 0:
            self._brush_on(cb, 0, beyond)
            self._look_through(cb)
        self._brush_on(cb, beyond, self._many)
        cb.endPass()

        if lit:
            for small, pipeline, bindings in (
                (self._small, self._cover, self._finds),
                (self._shine, self._glow, self._gleams),
            ):
                cb.beginPass(small, _NOTHING, clear)
                if self._outlined:  # without a card the light only grazes it: the outline cost a fifth of a picture
                    self._use(cb, pipeline, bindings, self._few)
                    cb.draw(3)
                cb.endPass()

        cb.beginPass(target, _NOTHING, clear)
        self._use(cb, self._cast, self._casts, self._size)
        cb.draw(4)
        if mouth is not None:
            self._use(cb, self._between, self._finds, self._size)
            cb.draw(4)
        self._use(cb, self._over, self._overs, self._size)
        cb.draw(3)
        self._use(cb, self._eye, self._lives, self._size)
        cb.draw(4, 2)
        cb.endPass()

    def _brush_on(self, cb: QRhiCommandBuffer, first: int, last: int) -> None:
        """These tufts, of those that show, from the farthest to the nearest."""
        self._use(cb, self._tuft, self._tufts, self._size)
        cb.setVertexInput(0, [(self._order, _CORNERS * 4 * first)])
        cb.draw(_CORNERS * (last - first))

    def _look_through(self, cb: QRhiCommandBuffer) -> None:
        """What is painted so far is beyond the mouth. It is as dark there as the mouth is where one looks through it; and
        whatever comes now, up to the near side of its window, is hidden behind that."""
        solid, soft, veil, _ = self._coat.fur.jaws.parts
        for painter in (self._dims, self._fills[0]):
            self._use(cb, *painter, self._size)
            cb.setStencilRef(1)
            cb.setVertexInput(0, [(self._soft_parts, 0)], self._fields, 0, QRhiCommandBuffer.IndexFormat.IndexUInt32)
            cb.drawIndexed(veil, 1, solid + soft)

    def _look_into(self, cb: QRhiCommandBuffer, which: int, size: tuple[int, int], *, veiled: bool = True) -> None:
        """Everything inside the mouth, through the window between the lips: in the whole picture, or in its square."""
        solid, soft, veil, window = self._coat.fur.jaws.parts
        whole = QRhiCommandBuffer.IndexFormat.IndexUInt32
        self._use(cb, *self._opens[which], size)
        cb.setStencilRef(1)
        cb.setVertexInput(0, [(self._soft_parts, 0)], self._fields, 0, whole)
        cb.drawIndexed(window, 1, solid + soft + veil)
        self._use(cb, *self._fills[which], size)
        cb.setStencilRef(1)
        cb.drawIndexed(soft + (veil if veiled else 0), 1, solid)
        cb.setVertexInput(0, [(self._solid, 0)], self._fields, 0, whole)
        cb.drawIndexed(solid)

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
        self, colours: list[QRhiColorAttachment], among: list[QRhiResource], depth: QRhiRenderBuffer | None = None
    ) -> tuple[QRhiTextureRenderTarget, QRhiRenderPassDescriptor]:
        what = QRhiTextureRenderTargetDescription()
        what.setColorAttachments(colours)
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
        *,
        mixes: bool = False,  # between two points of a texture there is some of both
    ) -> QRhiShaderResourceBindings:
        """The numbers of the moment, those of the eyes or of what bends for the shaders that ask for them, and some
        textures."""
        both = _Stage.VertexStage | _Stage.FragmentStage
        each = [QRhiShaderResourceBinding.uniformBuffer(0, both, self._frame)]
        if second is not None:
            each.append(QRhiShaderResourceBinding.uniformBuffer(1, both, second))
        samplers = {self._strands: self._soft, self._shadow: self._plain}
        for number, texture in enumerate(textures, 2):
            sampler = samplers.get(texture, self._plain if mixes else self._exact)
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

    def _hollow(
        self,
        fragment: str,
        numbers: QRhiBuffer,
        passes: QRhiRenderPassDescriptor,
        smooth: int = 1,
        *,
        through: bool = False,  # only where the window is; or else this is the window
        shows: bool = False,  # and leaves its colour there
        dims: bool = False,  # or only takes away from what is there already
    ) -> tuple[QRhiGraphicsPipeline, QRhiShaderResourceBindings]:
        """For what is inside the mouth. Each of them has bindings of its own: where they follow one another with the same,
        OpenGL gives the numbers of the moment to the first one only, and the next paints with those of a mouth before."""
        bindings = self._bindings([], self._sized, numbers)
        pipeline = self._rhi.newGraphicsPipeline()
        blend, compare = QRhiGraphicsPipeline.TargetBlend(), QRhiGraphicsPipeline.CompareOp
        if shows or dims:
            factor = QRhiGraphicsPipeline.BlendFactor
            blend.enable = True  # type: ignore[assignment]  # wrong in the stubs, as the next two
            blend.srcColor = blend.srcAlpha = factor.One if shows else factor.Zero  # type: ignore[assignment]
            blend.dstColor = blend.dstAlpha = factor.OneMinusSrcAlpha  # type: ignore[assignment]
        else:
            blend.colorWrite = QRhiGraphicsPipeline.ColorMaskComponent(0)  # type: ignore[assignment]
        pipeline.setTargetBlends([blend])
        pipeline.setFlags(QRhiGraphicsPipeline.Flag.UsesStencilRef)
        marks = QRhiGraphicsPipeline.StencilOpState()
        if through:
            marks.compareOp = compare.Equal  # type: ignore[assignment]
        else:
            marks.passOp = QRhiGraphicsPipeline.StencilOp.Replace  # type: ignore[assignment]
        pipeline.setStencilTest(True)
        pipeline.setStencilFront(marks)
        pipeline.setStencilBack(marks)
        pipeline.setCullMode(QRhiGraphicsPipeline.CullMode(0))
        pipeline.setDepthTest(through)
        pipeline.setDepthWrite(through)
        pipeline.setDepthOp(compare.LessOrEqual)
        pipeline.setSampleCount(smooth)
        pipeline.setShaderStages(
            [
                QRhiShaderStage(QRhiShaderStage.Type.Vertex, _shader("jaws.vert")),
                QRhiShaderStage(QRhiShaderStage.Type.Fragment, _shader(fragment)),
            ]
        )
        layout, four = QRhiVertexInputLayout(), QRhiVertexInputAttribute.Format.Float4
        layout.setBindings([QRhiVertexInputBinding(CORNER * 4)])
        layout.setAttributes([QRhiVertexInputAttribute(0, k, four, 16 * k) for k in range(CORNER // 4)])
        pipeline.setVertexInputLayout(layout)
        pipeline.setShaderResourceBindings(bindings)
        pipeline.setRenderPassDescriptor(passes)
        return self._keep(pipeline, self._sized), bindings


def _grain(reach: float) -> float:
    """How small the small copies of the picture are, for a light that comes so many points into the fur. It takes few
    steps, for they are made anew with each."""
    return max(1.0, math.exp2(round(2.0 * math.log2(max(reach, 1.0) / _ROUGH)) / 2.0))


def _shader(name: str) -> QShader:
    file = QFile(str(SHADERS / f"{name}.qsb"))
    if not file.open(QIODevice.OpenModeFlag.ReadOnly):
        raise RuntimeError(f"cannot read {name}")
    shader = QShader.fromSerialized(file.readAll())
    if not shader.isValid():
        raise RuntimeError(f"{name} is not a shader")
    return shader
