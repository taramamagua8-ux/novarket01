import unittest
import uuid

import app as novarket


class NovarketSmokeTests(unittest.TestCase):
    def setUp(self):
        novarket.app.config.update(TESTING=True)
        self.client = novarket.app.test_client()

    def test_get_routes_do_not_fail(self):
        paths = (
            "/", "/logout", "/acceso", "/pagina", "/login",
            "/volver_menu", "/pagina_invitado", "/menu_vendedor",
            "/espera", "/menu", "/cuenta_usuario", "/usuario",
            "/vendedor", "/mi_local", "/local-usuario",
            "/formulario_cliente", "/formulario_vendedor",
            "/menu_cliente", "/historia", "/carrito2", "/producto",
            "/formulario", "/admin_vendedores",
            "/seleccionar_cuenta", "/productos_vendedor",
            "/promociones_usuario", "/promociones_vendedor",
        )
        for path in paths:
            with self.subTest(path=path):
                self.assertLess(self.client.get(path).status_code, 500)

    def test_integrated_templates_are_linked_from_role_menus(self):
        acceso = self.client.get("/acceso").data
        cliente = self.client.get("/menu_cliente").data
        vendedor = self.client.get("/menu_vendedor").data

        self.assertIn(b"/seleccionar_cuenta", acceso)
        self.assertIn(b"/promociones_usuario", cliente)
        self.assertIn(b"/productos_vendedor", vendedor)
        self.assertIn(b"/promociones_vendedor", vendedor)

        for path in ("/seleccionar_cuenta", "/promociones_usuario"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_catalog_management_requires_vendor_login(self):
        self.assertEqual(self.client.get("/productos_vendedor").status_code, 302)
        self.assertEqual(self.client.get("/promociones_vendedor").status_code, 302)

    def test_vendor_catalog_and_customer_promotions_are_persistent(self):
        product_name = f"Producto-{uuid.uuid4().hex}"

        def cleanup():
            cursor = novarket.conexion.cursor()
            cursor.execute("DELETE FROM producto WHERE Marca=%s", (product_name,))
            novarket.conexion.commit()
            cursor.close()

        self.addCleanup(cleanup)
        login = self.client.post(
            "/login",
            data={"email": "raul@gmail.com", "password": "12345"},
        )
        self.assertEqual(login.status_code, 302)

        response = self.client.post(
            "/productos_vendedor",
            data={
                "nombre": product_name, "precio": "200.00",
                "peso": "500g", "tamano": "Grande",
            },
        )
        self.assertEqual(response.status_code, 302)

        cursor = novarket.conexion.cursor()
        cursor.execute(
            "SELECT id_producto FROM producto WHERE Marca=%s", (product_name,)
        )
        product_id = cursor.fetchone()[0]
        cursor.close()
        self.assertIn(product_name.encode(), self.client.get("/productos_vendedor").data)

        response = self.client.post(
            "/promociones_vendedor",
            data={
                "id_producto": str(product_id), "descuento": "25",
                "precio_total": "150.00",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(product_name.encode(), self.client.get("/promociones_usuario").data)

        cursor = novarket.conexion.cursor()
        cursor.execute(
            "SELECT id_promociones FROM promociones WHERE id_producto=%s",
            (product_id,),
        )
        promotion_id = cursor.fetchone()[0]
        cursor.close()

        self.assertEqual(
            self.client.post(f"/eliminar_promocion/{promotion_id}").status_code,
            302,
        )
        self.assertEqual(
            self.client.post(f"/eliminar_producto/{product_id}").status_code,
            302,
        )

    def test_vendor_cannot_delete_another_sellers_catalog(self):
        product_name = f"Protegido-{uuid.uuid4().hex}"
        cursor = novarket.conexion.cursor()
        cursor.execute(
            """
            INSERT INTO producto (precio, Marca, Peso, Tamaño, vendedor_id)
            VALUES (100, %s, '', '', 1)
            """,
            (product_name,),
        )
        product_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO promociones (Descuento, Precio_total, id_producto)
            VALUES (10, 90, %s)
            """,
            (product_id,),
        )
        promotion_id = cursor.lastrowid
        novarket.conexion.commit()

        with self.client.session_transaction() as session:
            session["tipo_usuario"] = "vendedor"
            session["vendedor_id"] = 2

        self.client.post(f"/eliminar_promocion/{promotion_id}")
        self.client.post(f"/eliminar_producto/{product_id}")

        cursor.execute("SELECT COUNT(*) FROM producto WHERE id_producto=%s", (product_id,))
        self.assertEqual(cursor.fetchone()[0], 1)
        cursor.execute(
            "SELECT COUNT(*) FROM promociones WHERE id_promociones=%s",
            (promotion_id,),
        )
        self.assertEqual(cursor.fetchone()[0], 1)

        cursor.execute("DELETE FROM producto WHERE id_producto=%s", (product_id,))
        novarket.conexion.commit()
        cursor.close()

    def test_seed_customer_can_log_in_and_open_account(self):
        response = self.client.post(
            "/login",
            data={"email": "gael38304@gmail.com", "password": "12345"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/menu_cliente")
        self.assertEqual(self.client.get("/cuenta_usuario").status_code, 200)

    def test_customer_registration_stores_session(self):
        email = f"test-{uuid.uuid4().hex}@example.com"
        response = self.client.post(
            "/menu",
            data={
                "usuario": "Prueba", "correo": email, "password": "prueba",
                "telefono": "0000000000", "sexo": "Otro", "cp": "00000",
                "colonia_barrio": "Centro", "calle": "Prueba",
                "num_ext": "1", "num_int": "1",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/cuenta_usuario").status_code, 200)

        cursor = novarket.conexion.cursor()
        cursor.execute("DELETE FROM clientes WHERE correo=%s", (email,))
        novarket.conexion.commit()
        cursor.close()

    def test_local_can_be_updated(self):
        self.client.post(
            "/login",
            data={"email": "raul@gmail.com", "password": "12345"},
        )
        response = self.client.post(
            "/guardar_local",
            data={
                "nombre": "Local Novarket", "tipo": "Productos variados",
                "horario": "09:00 - 18:00", "encargado": "Administrador",
                "telefono": "",
            },
        )
        self.assertEqual(response.status_code, 302)

    def test_local_cards_open_database_detail_with_products(self):
        product_name = f"Local-{uuid.uuid4().hex}"

        def cleanup():
            cursor = novarket.conexion.cursor()
            cursor.execute("DELETE FROM producto WHERE Marca=%s", (product_name,))
            novarket.conexion.commit()
            cursor.close()

        self.addCleanup(cleanup)
        cursor = novarket.conexion.cursor()
        cursor.execute(
            """
            INSERT INTO producto (precio, Marca, Peso, Tamaño, vendedor_id)
            VALUES (50, %s, '1kg', 'Mediano', 1)
            """,
            (product_name,),
        )
        novarket.conexion.commit()
        cursor.close()

        for path in ("/pagina_invitado", "/menu_cliente", "/menu_vendedor"):
            with self.subTest(path=path):
                self.assertIn(b"/local/1", self.client.get(path).data)

        detail = self.client.get("/local/1")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Local Novarket", detail.data)
        self.assertIn(product_name.encode(), detail.data)
        self.assertEqual(self.client.get("/local/999999").status_code, 404)

    def test_each_vendor_creates_or_updates_only_their_local(self):
        cursor = novarket.conexion.cursor()
        cursor.execute("DELETE FROM local WHERE vendedor_id=2")
        novarket.conexion.commit()
        cursor.close()

        with self.client.session_transaction() as session:
            session["tipo_usuario"] = "vendedor"
            session["vendedor_id"] = 2

        response = self.client.post(
            "/guardar_local",
            data={
                "nombre": "Local Gabriela", "tipo": "Ropa",
                "horario": "10:00 - 17:00", "encargado": "Gabriela",
                "telefono": "5550000000",
            },
        )
        self.assertEqual(response.status_code, 302)

        cursor = novarket.conexion.cursor()
        cursor.execute("SELECT nombre_local FROM local WHERE vendedor_id=2")
        self.assertEqual(cursor.fetchone()[0], "Local Gabriela")
        cursor.execute("SELECT nombre_local FROM local WHERE vendedor_id=1")
        self.assertEqual(cursor.fetchone()[0], "Local Novarket")
        cursor.execute("DELETE FROM local WHERE vendedor_id=2")
        novarket.conexion.commit()
        cursor.close()

    def test_vendor_registration_and_approval(self):
        email = f"seller-{uuid.uuid4().hex}@example.com"
        response = self.client.post(
            "/formulario_vendedor",
            data={
                "usuario": "Vendedor prueba", "email": email,
                "password": "prueba", "telefono": "0000000000",
                "sexo": "Otro", "cp": "00000", "calle": "Prueba",
                "num_ext": "1", "num_int": "1",
            },
        )
        self.assertEqual(response.status_code, 302)

        cursor = novarket.conexion.cursor()
        cursor.execute("SELECT id, estado FROM vendedores WHERE email=%s", (email,))
        vendedor_id, estado = cursor.fetchone()
        self.assertEqual(estado, "pendiente")

        response = self.client.post(f"/aprobar_vendedor/{vendedor_id}")
        self.assertEqual(response.status_code, 302)
        cursor.execute("SELECT estado FROM vendedores WHERE id=%s", (vendedor_id,))
        self.assertEqual(cursor.fetchone()[0], "aprobado")

        cursor.execute("DELETE FROM vendedores WHERE id=%s", (vendedor_id,))
        novarket.conexion.commit()
        cursor.close()


if __name__ == "__main__":
    unittest.main()
