import { useEffect, useRef, useState } from "react";
import { getRoomImage } from "../api";

const POLL_MS = 3000;
const MAX_POLLS = 50; // ~2.5 min max

export default function RoomImage({ sessionId, currentRoom }) {
  const [imageData, setImageData] = useState(null);
  const [status, setStatus] = useState("idle");
  const polls = useRef(0);

  useEffect(() => {
    if (!sessionId || !currentRoom) return;
    setImageData(null);
    setStatus("pending");
    polls.current = 0;

    const id = setInterval(async () => {
      if (++polls.current > MAX_POLLS) {
        setStatus("error");
        clearInterval(id);
        return;
      }
      try {
        const data = await getRoomImage(sessionId, currentRoom);
        if (data.status === "ready") {
          setImageData(data.image_data);
          setStatus("ready");
          clearInterval(id);
        } else if (data.status === "error") {
          setStatus("error");
          clearInterval(id);
        }
        // "pending" / "not_started" → keep polling
      } catch {
        setStatus("error");
        clearInterval(id);
      }
    }, POLL_MS);

    return () => clearInterval(id);
  }, [sessionId, currentRoom]);

  if (status === "ready" && imageData) {
    return (
      <div className="w-full aspect-[3/2] max-h-[54vh] overflow-hidden border-b border-stone-800 shrink-0 bg-stone-950">
        <img src={imageData} alt="Room" className="w-full h-full object-cover" />
      </div>
    );
  }

  if (status === "pending") {
    return <div className="w-full aspect-[3/2] max-h-[54vh] bg-stone-900 border-b border-stone-800 animate-pulse shrink-0" />;
  }

  if (status === "error") {
    return (
      <div className="w-full aspect-[3/2] max-h-[54vh] bg-stone-900 border-b border-stone-800 shrink-0 flex items-center justify-center">
        <span className="text-stone-600 text-xs">image unavailable</span>
      </div>
    );
  }

  // idle: render nothing
  return null;
}
