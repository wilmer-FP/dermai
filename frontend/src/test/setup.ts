import "@testing-library/jest-dom/vitest";

// La vista previa usa URL de objeto. Las de jsdom solo aceptan sus propios Blob, no los de Vitest.
URL.createObjectURL = () => "blob:preview";
URL.revokeObjectURL = () => undefined;
