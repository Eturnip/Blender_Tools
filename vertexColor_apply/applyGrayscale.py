bl_info = {
    "name": "Color Face Islands from Palette",
    "author": "Blender Tools",
    "version": (1, 0, 0),
    "blender": (3, 3, 0),
    "location": "View3D > Sidebar > Vertex Color",
    "description": "Assign palette colors to connected face islands",
    "category": "Mesh",
}

import bpy


def palette_has_colors(_self, palette):
    return bool(palette.colors)


class MESH_OT_color_islands_from_palette(bpy.types.Operator):
    """Color each edge-connected face island using the selected palette"""

    bl_idname = "mesh.color_islands_from_palette"
    bl_label = "Apply Palette to Islands"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and obj.mode == "OBJECT"

    def execute(self, context):
        obj = context.active_object
        mesh = obj.data
        palette = context.scene.vertex_color_island_palette

        if palette is None or not palette.colors:
            self.report({"ERROR"}, "Choose a palette containing at least one color")
            return {"CANCELLED"}

        color_attribute = mesh.color_attributes.active_color
        if color_attribute is None:
            self.report({"ERROR"}, "The active mesh has no active color attribute")
            return {"CANCELLED"}
        if color_attribute.domain != "CORNER":
            self.report({"ERROR"}, "The active color attribute must use the Face Corner domain")
            return {"CANCELLED"}
        if color_attribute.data_type not in {"FLOAT_COLOR", "BYTE_COLOR"}:
            self.report({"ERROR"}, "The active color attribute must store color values")
            return {"CANCELLED"}
        if not mesh.polygons:
            self.report({"WARNING"}, "The active mesh has no faces")
            return {"CANCELLED"}

        palette_colors = [
            (color.color[0], color.color[1], color.color[2], 1.0)
            for color in palette.colors
        ]
        edge_faces = {}
        for polygon in mesh.polygons:
            vertices = polygon.vertices
            for index, vertex in enumerate(vertices):
                next_vertex = vertices[(index + 1) % len(vertices)]
                edge_key = (min(vertex, next_vertex), max(vertex, next_vertex))
                edge_faces.setdefault(edge_key, []).append(polygon.index)

        face_edges = [[] for _ in mesh.polygons]
        for edge_key, face_indices in edge_faces.items():
            for face_index in face_indices:
                face_edges[face_index].append(edge_key)

        unvisited_faces = set(range(len(mesh.polygons)))
        island_count = 0

        while unvisited_faces:
            root_face = min(unvisited_faces)
            unvisited_faces.remove(root_face)
            island_faces = [root_face]
            queue = [root_face]
            queue_index = 0

            while queue_index < len(queue):
                current_face = queue[queue_index]
                queue_index += 1
                for edge_key in face_edges[current_face]:
                    for linked_face in edge_faces[edge_key]:
                        if linked_face in unvisited_faces:
                            unvisited_faces.remove(linked_face)
                            island_faces.append(linked_face)
                            queue.append(linked_face)

            color = palette_colors[island_count % len(palette_colors)]
            for face_index in island_faces:
                polygon = mesh.polygons[face_index]
                for loop_index in polygon.loop_indices:
                    color_attribute.data[loop_index].color = color

            island_count += 1

        mesh.update()
        self.report(
            {"INFO"},
            f"Applied '{palette.name}' to {island_count} face island(s)",
        )
        return {"FINISHED"}


class VIEW3D_PT_color_islands_from_palette(bpy.types.Panel):
    bl_label = "Face Island Colors"
    bl_idname = "VIEW3D_PT_color_islands_from_palette"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Vertex Color"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object

        layout.prop(scene, "vertex_color_island_palette", text="Palette")

        color_attribute = obj.data.color_attributes.active_color
        if color_attribute is None:
            layout.label(text="No active color attribute", icon="INFO")
        else:
            layout.label(text=f"Target: {color_attribute.name}")

        row = layout.row()
        row.enabled = scene.vertex_color_island_palette is not None
        row.operator(
            MESH_OT_color_islands_from_palette.bl_idname,
            icon="COLOR",
        )


classes = (
    MESH_OT_color_islands_from_palette,
    VIEW3D_PT_color_islands_from_palette,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.vertex_color_island_palette = bpy.props.PointerProperty(
        name="Palette",
        description="Palette datablock to use for face islands",
        type=bpy.types.Palette,
        poll=palette_has_colors,
    )


def unregister():
    del bpy.types.Scene.vertex_color_island_palette
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
