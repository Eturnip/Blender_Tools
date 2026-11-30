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
        return (
            context.mode == "OBJECT"
            and any(obj.type == "MESH" for obj in context.selected_objects)
        )

    def execute(self, context):
        palette = context.scene.vertex_color_island_palette

        if palette is None or not palette.colors:
            self.report({"ERROR"}, "Choose a palette containing at least one color")
            return {"CANCELLED"}

        mesh_objects = [
            obj for obj in context.selected_objects if obj.type == "MESH"
        ]
        meshes = {}
        for obj in mesh_objects:
            mesh = obj.data
            meshes.setdefault(mesh.as_pointer(), mesh)

        color_attributes = {}
        for mesh in meshes.values():
            color_attribute = mesh.color_attributes.active_color
            if color_attribute is not None and color_attribute.domain != "CORNER":
                self.report(
                    {"ERROR"},
                    f"Mesh '{mesh.name}' active color attribute must use the Face Corner domain",
                )
                return {"CANCELLED"}
            if color_attribute is not None and color_attribute.data_type not in {
                "FLOAT_COLOR",
                "BYTE_COLOR",
            }:
                self.report(
                    {"ERROR"},
                    f"Mesh '{mesh.name}' active color attribute must store color values",
                )
                return {"CANCELLED"}
            if color_attribute is None:
                color_attribute = next(
                    (
                        attribute
                        for attribute in mesh.color_attributes
                        if attribute.domain == "CORNER"
                        and attribute.data_type in {"FLOAT_COLOR", "BYTE_COLOR"}
                    ),
                    None,
                )
            color_attributes[mesh.as_pointer()] = color_attribute

        if not any(mesh.polygons for mesh in meshes.values()):
            self.report({"WARNING"}, "The selected mesh objects have no faces")
            return {"CANCELLED"}

        for mesh_pointer, mesh in meshes.items():
            color_attribute = color_attributes[mesh_pointer]
            if color_attribute is None:
                color_attribute = mesh.color_attributes.new(
                    name="IslandColors",
                    type="BYTE_COLOR",
                    domain="CORNER",
                )
            mesh.color_attributes.active_color_index = next(
                index
                for index, attribute in enumerate(mesh.color_attributes)
                if attribute == color_attribute
            )
            color_attributes[mesh_pointer] = color_attribute

        palette_colors = [
            (color.color[0], color.color[1], color.color[2], 1.0)
            for color in palette.colors
        ]
        total_islands = 0
        for mesh_pointer, mesh in meshes.items():
            total_islands += color_mesh_islands(
                mesh,
                palette_colors,
                color_attributes[mesh_pointer],
            )

        self.report(
            {"INFO"},
            f"Applied '{palette.name}' to {len(mesh_objects)} selected mesh "
            f"object(s): {total_islands} face island(s)",
        )
        return {"FINISHED"}


def color_mesh_islands(mesh, palette_colors, color_attribute):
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
    return island_count


class VIEW3D_PT_color_islands_from_palette(bpy.types.Panel):
    bl_label = "Face Island Colors"
    bl_idname = "VIEW3D_PT_color_islands_from_palette"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Vertex Color"

    @classmethod
    def poll(cls, context):
        return any(obj.type == "MESH" for obj in context.selected_objects)

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object
        mesh_objects = [
            selected_obj
            for selected_obj in context.selected_objects
            if selected_obj.type == "MESH"
        ]

        layout.prop(scene, "vertex_color_island_palette", text="Palette")
        layout.label(text=f"{len(mesh_objects)} mesh object(s) selected")

        if obj is not None and obj.type == "MESH":
            color_attribute = obj.data.color_attributes.active_color
            if color_attribute is None:
                layout.label(
                    text="Face Corner color attribute will be selected or created",
                    icon="INFO",
                )
            else:
                layout.label(text=f"Active target: {color_attribute.name}")
        else:
            layout.label(text="Uses each mesh's active color attribute")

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
