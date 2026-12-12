import { useState } from "react";
import type { ContentBlock } from "./types";

function humanSize(bytes?: number): string {
  if (!bytes) return "";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[index]}`;
}

export function ImageBlock({
  block,
}: {
  block: Extract<ContentBlock, { type: "image" }>;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <figure className="media-block image-block">
        <button
          type="button"
          className="media-image-button"
          onClick={() => setOpen(true)}
          title="Ampliar imagen"
        >
          <img
            src={block.url}
            alt={block.alt || block.caption || "Imagen generada"}
            loading="lazy"
            decoding="async"
            style={
              block.width && block.height
                ? { aspectRatio: `${block.width} / ${block.height}` }
                : undefined
            }
          />
          <span className="media-expand">Ampliar</span>
        </button>
        {(block.caption || block.alt) && (
          <figcaption>{block.caption || block.alt}</figcaption>
        )}
        <div className="media-actions">
          <a href={block.url} download target="_blank" rel="noreferrer">
            Descargar imagen
          </a>
          {block.mime && <span>{block.mime}</span>}
          {block.width && block.height && (
            <span>
              {block.width}×{block.height}
            </span>
          )}
          {block.size_bytes && <span>{humanSize(block.size_bytes)}</span>}
        </div>
      </figure>

      {open && (
        <div
          className="media-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label="Imagen ampliada"
          onClick={() => setOpen(false)}
        >
          <button
            type="button"
            className="media-lightbox-close"
            onClick={() => setOpen(false)}
            aria-label="Cerrar"
          >
            ×
          </button>
          <img
            src={block.url}
            alt={block.alt || block.caption || "Imagen generada"}
            onClick={(event) => event.stopPropagation()}
          />
        </div>
      )}
    </>
  );
}

export function VideoBlock({
  block,
}: {
  block: Extract<ContentBlock, { type: "video" }>;
}) {
  return (
    <figure className="media-block video-block">
      <video
        controls
        preload="metadata"
        poster={block.poster}
        playsInline
        style={
          block.width && block.height
            ? { aspectRatio: `${block.width} / ${block.height}` }
            : undefined
        }
      >
        <source src={block.url} type={block.mime || "video/mp4"} />
        Tu navegador no puede reproducir este vídeo.
      </video>
      {(block.caption || block.alt) && (
        <figcaption>{block.caption || block.alt}</figcaption>
      )}
      <div className="media-actions">
        <a href={block.url} download target="_blank" rel="noreferrer">
          Descargar vídeo
        </a>
        {block.mime && <span>{block.mime}</span>}
        {block.duration_seconds && (
          <span>{block.duration_seconds.toFixed(1)}s</span>
        )}
        {block.size_bytes && <span>{humanSize(block.size_bytes)}</span>}
      </div>
    </figure>
  );
}

export function MediaBlock({ block }: { block: ContentBlock }) {
  if (block.type === "image") return <ImageBlock block={block} />;
  if (block.type === "video") return <VideoBlock block={block} />;
  if (block.type === "audio") {
    return (
      <figure className="media-block audio-block">
        <audio controls preload="metadata" src={block.url} />
        {(block.caption || block.alt) && (
          <figcaption>{block.caption || block.alt}</figcaption>
        )}
        <div className="media-actions">
          <a href={block.url} download target="_blank" rel="noreferrer">
            Descargar audio
          </a>
        </div>
      </figure>
    );
  }
  return null;
}
